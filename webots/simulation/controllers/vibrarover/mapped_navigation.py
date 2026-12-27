"""Webots-only localizer and waypoint planner for the editable round-hole course.

The decision tree still classifies range readings. For navigation on this
simulated course, the Supervisor provides the floor layout and collision
geometry, and GPS supplies position independently of wheel slip.
"""
from dataclasses import dataclass
from heapq import heappop, heappush
from math import atan2, ceil, cos, hypot, inf, isfinite, sin

from hazard_tree import predict_hazard
from navigation import Motion, angular_error, clamp
from rover_logic import terrain_speed

FLOOR = (-2.45, 3.17, -1.175, 1.175)
AXLE_OFFSET_M = 0.029  # Measured from the GPS/chassis origin toward the front.
GOAL = (2.76 + AXLE_OFFSET_M, 0.0)
EDGE_MARGIN = 0.265
PLAN_CLEARANCE = 0.182
TRACK_CLEARANCE = 0.153
# Plan about the drive axle: pure turns rotate the chassis origin around it.
# The furthest body corner from that axle is hypot(.098+.029, .071) < .146 m.
# ROVER_COLLISION_RADIUS is about the chassis/GPS origin, for test measurements.
ROVER_COLLISION_RADIUS = 0.123
AXLE_COLLISION_RADIUS = 0.146
NARROW_CLEARANCE = 0.154
NARROW_TRACK_CLEARANCE = AXLE_COLLISION_RADIUS + 0.001
GRID = 0.04
NARROW_GRID = 0.02
REJOIN_LEAD = 0.27
# The next obstacle must not cover the attempted centreline return waypoint.
CLUSTER_GAP = REJOIN_LEAD + PLAN_CLEARANCE + 0.02
UNKNOWN_LIMIT = 16


@dataclass(frozen=True)
class Hazard:
    kind: str
    x: float
    y: float
    a: float             # half-width of a box in its local x axis, or disk radius
    b: float = 0.0       # zero denotes a disk
    yaw: float = 0.0

    def distance(self, x, y):
        dx, dy = x - self.x, y - self.y
        if self.b == 0:
            return max(0.0, hypot(dx, dy) - self.a)
        c, s = cos(self.yaw), sin(self.yaw)
        u, v = dx*c + dy*s, dy*c - dx*s
        return hypot(max(0.0, abs(u) - self.a), max(0.0, abs(v) - self.b))

    def x_extent(self):
        amount = abs(cos(self.yaw))*self.a + abs(sin(self.yaw))*self.b
        return self.x - amount, self.x + amount


def field(node, name):
    declared = node.getField(name)
    return node.getBaseNodeField(name) if declared is None and node.isProto() else declared


def child_nodes(node, name="children"):
    member = field(node, name)
    if member is not None:
        for i in range(member.getCount()):
            child = member.getMFNode(i)
            if child is not None:
                yield child


def compose_matrix(a, b):
    return tuple(sum(a[3*i+k] * b[3*k+j] for k in range(3)) for i in range(3) for j in range(3))


def transform(t, r, p):
    return tuple(t[i] + sum(r[3*i+j]*p[j] for j in range(3)) for i in range(3))


def local_rotation(values):
    x, y, z, angle = values
    norm = hypot(x, y, z)
    if norm < 1e-8:
        return (1, 0, 0, 0, 1, 0, 0, 0, 1)
    x, y, z = x/norm, y/norm, z/norm
    s, c = sin(angle), cos(angle)
    d = 1-c
    return (c+x*x*d, x*y*d-z*s, x*z*d+y*s,
            y*x*d+z*s, c+y*y*d, y*z*d-x*s,
            z*x*d-y*s, z*y*d+x*s, c+z*z*d)


def collision_parts(node, t, r, name):
    kind = node.getTypeName()
    if kind in ("Pose", "Transform"):
        # Compound bounding objects often wrap a Box in a translated Pose.
        shift, rotation = field(node, "translation"), field(node, "rotation")
        if shift:
            t = transform(t, r, shift.getSFVec3f())
        if rotation:
            r = compose_matrix(r, local_rotation(rotation.getSFRotation()))
    if kind in ("Pose", "Transform", "Group"):
        for child in child_nodes(node):
            yield from collision_parts(child, t, r, name)
    elif kind == "Box":
        half = tuple(v/2 for v in field(node, "size").getSFVec3f())
        projected_z = sum(abs(r[6+j])*half[j] for j in range(3))
        if t[2] + projected_z <= 0.012 or t[2] - projected_z > 0.13:
            return  # Floor pieces and overhead geometry are not walls.
        if abs(r[8]) > 0.999:
            yield Hazard("OBSTACLE", t[0], t[1], half[0], half[1], atan2(r[3], r[0]))
        else:
            ax, ay = (sum(abs(r[3*i+j])*half[j] for j in range(3)) for i in range(2))
            yield Hazard("OBSTACLE", t[0], t[1], ax, ay)
    elif kind in ("Cylinder", "Sphere"):
        radius = field(node, "radius").getSFFloat()
        height = field(node, "height").getSFFloat() if kind == "Cylinder" else 2*radius
        if "fond" in name.casefold() and t[2] < -0.10:
            yield Hazard("TROU", t[0], t[1], radius)
        else:
            # The bounding sphere also covers tilted cylinders.
            upright = abs(r[8]) > 0.999
            reach_z = height/2 if upright else hypot(radius, height/2)
            if t[2]+reach_z > 0.012 and t[2]-reach_z < 0.13:
                yield Hazard("OBSTACLE", t[0], t[1], radius if upright else hypot(radius, height/2))


def read_course_layout(robot, self_id):
    def scan(nodes):
        for node in nodes:
            if node.getId() == self_id:
                continue
            kind = node.getBaseTypeName()
            bounds = field(node, "boundingObject") if kind in ("Solid", "Robot") else None
            if bounds is not None:
                geometry = bounds.getSFNode()
                if geometry is not None:
                    name = field(node, "name")
                    yield from collision_parts(geometry, node.getPosition(), node.getOrientation(),
                                               name.getSFString() if name else "")
            if kind in ("Group", "Pose", "Transform", "Solid"):
                yield from scan(child_nodes(node))
    return tuple(Hazard(o.kind, round(o.x,3), round(o.y,3), round(o.a,3), round(o.b,3), round(o.yaw,3))
                 for o in scan(child_nodes(robot.getRoot())))


def on_floor(x, y, pad=0.0):
    return FLOOR[0]+pad <= x <= FLOOR[1]-pad and FLOOR[2]+pad <= y <= FLOOR[3]-pad


def free(p, hazards, clearance=PLAN_CLEARANCE):
    return on_floor(*p, EDGE_MARGIN) and all(o.distance(*p) >= clearance for o in hazards)


def segment_clear(a, b, hazards, clearance=PLAN_CLEARANCE):
    dx, dy = b[0]-a[0], b[1]-a[1]
    steps = max(1, ceil(hypot(dx, dy)/0.013))
    return all(free((a[0]+dx*i/steps, a[1]+dy*i/steps), hazards, clearance) for i in range(steps+1))


def find_path(start, goal, hazards, clearance=PLAN_CLEARANCE, grid=GRID, track=TRACK_CLEARANCE):
    def clear(a, b, safety=clearance):
        return segment_clear(a, b, hazards, safety)

    if clear(start, goal):
        return [goal]
    if not free(start, hazards, track) or not free(goal, hazards, clearance):
        return None
    def coord(k):
        return (k[0]*grid, k[1]*grid)
    sx, sy = (round(v/grid) for v in start)
    roots = [(i,j) for i in range(sx-2,sx+3) for j in range(sy-2,sy+3)
             if free(coord((i,j)), hazards, clearance) and clear(start, coord((i,j)), track)]
    queue, costs, links, valid = [], {}, {}, {}
    for k in sorted(roots, key=lambda p: (hypot(p[0]*grid-start[0], p[1]*grid-start[1]), -p[1])):
        cost = hypot(k[0]*grid-start[0], k[1]*grid-start[1])
        costs[k], links[k] = cost, None
        heappush(queue, (cost+hypot(k[0]*GRID-goal[0],k[1]*GRID-goal[1]), cost, k))
    while queue:
        _, cost, k = heappop(queue)
        if cost != costs[k]:
            continue
        p = coord(k)
        if hypot(p[0]-goal[0],p[1]-goal[1]) <= 0.085 and clear(p, goal):
            points = [goal]
            while k is not None:
                points.append(coord(k))
                k = links[k]
            points.reverse()
            # Line-of-sight shortcutting keeps arcs compact without cutting corners.
            reduced, anchor = [], start
            i = 0
            while i < len(points):
                j = len(points)-1
                while j > i and not clear(anchor, points[j]):
                    j -= 1
                reduced.append(points[j])
                anchor, i = points[j], j+1
            return reduced
        for dx,dy in ((1,0),(1,1),(1,-1),(0,1),(0,-1),(-1,1),(-1,-1),(-1,0)):
            nk = k[0]+dx, k[1]+dy
            q = coord(nk)
            if nk not in valid:
                valid[nk] = free(q, hazards, clearance)
            if not valid[nk] or not clear(p, q):
                continue
            nc = cost + grid*hypot(dx,dy)*(1 + 0.32*abs(q[1]) + 0.2*(dx < 0))
            if nc < costs.get(nk,inf):
                costs[nk],links[nk] = nc,k
                heappush(queue,(nc+hypot(q[0]-goal[0],q[1]-goal[1]),nc,nk))
    return None


class MappedNavigator:
    def __init__(self):
        self.hazards = ()
        self.learned = []
        self.path = []
        self.target = None
        self.active = None
        self.detected = "LIBRE"
        self.phase = "suivi"
        self.side = 0
        self.completed_detours = 0
        self.group_extent = None
        self.last_pose = None
        self.replan_at = 0.0
        self.sensor_hold = 0
        self.narrow = False

    def update_layout(self, hazards):
        # Static placed obstacles retain exact coordinates. Replan after an edit.
        if hazards != self.hazards:
            self.hazards = hazards
            self.learned.clear()
            self.path.clear()
            self.target = None
            self.active = None
            self.phase = "suivi"
            self.replan_at = 0.0
            self.sensor_hold = 0
            self.narrow = False

    def motion(self, label, surface, left=0.0, right=0.0):
        return Motion(label, self.phase, left, right, surface == "rugueux", self.detected, self.active)

    def detect_readings(self, x, y, yaw, front, grounds):
        c, s = cos(yaw), sin(yaw)
        down_probes = [(x+.225*c-off*s, y+.225*s+off*c) for off in (.053,-.053)]
        hits = []
        ground = max(grounds)
        self.detected = predict_hazard(round(front*1000),round(ground*1000))
        for (px,py),g in zip(down_probes,grounds):
            if g >= 0.345:
                self.detected = "BORD DE PISTE" if not on_floor(px,py) else "SOL NON MESURE"
            if g > .131 and on_floor(px,py):
                kind = "SOL NON MESURE" if g >= .345 else "TROU"
                hits.append(Hazard(kind,px,py,.14))
        if front <= .221:
            hits.append(Hazard("OBSTACLE",x+(.106+front+.055)*c,y+(.106+front+.055)*s,.15))
        new_hazard = False
        for hit in hits:
            if len(self.learned) < UNKNOWN_LIMIT and not any(o.distance(hit.x,hit.y)<.15
                                                            for o in (*self.hazards,*self.learned)):
                self.learned.append(hit)
                new_hazard = True
        if new_hazard:
            self.path.clear()
            self.target = None
            self.active = None
            self.phase = "suivi"
            self.replan_at = 0.0

    def group_ahead(self, x, hazards):
        blockers = []
        for h in hazards:
            lo, hi = h.x_extent()
            # The built-in track centerline is y=0. An off-center block can still
            # constrain A* when a detour is planned around an adjoining hazard.
            if hi+PLAN_CLEARANCE < x:
                continue
            steps = max(1,ceil((hi-lo)/.045))
            if min(h.distance(lo+(hi-lo)*i/steps,0.0) for i in range(steps+1)) < PLAN_CLEARANCE:
                blockers.append((lo,hi,h.kind))
        blockers.sort()
        if not blockers:
            return None
        start, end, kind = blockers[0]
        # Let the range tree see the hazard on the normal approach. The map
        # can begin the turn anyway when a narrow ray misses a mapped corner.
        if start - x > (.215 if kind in ("TROU", "SOL NON MESURE") else .325) and self.detected != kind:
            return None
        for lo,hi,label in blockers[1:]:
            if lo > end + CLUSTER_GAP:
                break
            end = max(end,hi)
        return start,end,kind

    def update(self, surface, pose, front, grounds, now):
        gps_x,gps_y,yaw = pose
        x = gps_x + AXLE_OFFSET_M*cos(yaw)
        y = gps_y + AXLE_OFFSET_M*sin(yaw)
        if not all(isfinite(v) and v >= 0 for v in (front,*grounds)):
            self.detected = "INCONNU"
            return self.motion("CAPTEUR INDISPONIBLE", surface)
        if self.last_pose and hypot(x-self.last_pose[0],y-self.last_pose[1]) > .14:
            self.target, self.active = None,None
            self.path.clear()
            self.phase = "suivi"
            self.replan_at = 0.0
        self.last_pose = (x,y)
        self.detect_readings(gps_x,gps_y,yaw,front,grounds)
        hazards = (*self.hazards,*self.learned)
        if not on_floor(gps_x,gps_y,TRACK_CLEARANCE):
            self.phase = "bloque"
            self.detected = "BORD DE PISTE"
            return self.motion("ARRET - BORD DE PISTE", surface)

        if self.active and not self.path and self.target and hypot(self.target[0]-x,y-self.target[1]) < .055:
            self.completed_detours += 1
            self.active, self.target = None,None
            self.phase = "suivi"
            self.side = 0
        if x >= GOAL[0]-.022 and abs(y) < .07:
            self.phase = "arrivee"
            return self.motion("PARCOURS TERMINE", surface)

        if self.target is None:
            group = self.group_ahead(gps_x,hazards)  # range thresholds are measured from the chassis
            if group is not None:
                lo,hi,kind = group
                self.group_extent = (lo,hi)
                self.target = (min(GOAL[0],hi+REJOIN_LEAD),0.0)
                self.active = kind
                self.side = 0
                self.replan_at = 0.0
            else:
                self.phase = "suivi"
                state, speed = terrain_speed(surface)
                err = angular_error(clamp(-1.65*y,-.4,.4),yaw)
                if abs(err) > .23:
                    turn = clamp(5*err,-4,4)
                    return self.motion(state,surface,-turn,turn)
                # Leave room for the downward probe to observe the hole before
                # the fallback starts a generic detour from the axle position.
                predicted = (x+.026*cos(yaw),y+.026*sin(yaw))
                if not free(predicted,hazards,TRACK_CLEARANCE) or front<.09:
                    self.target, self.active = GOAL, "DETOUR"
                    self.group_extent = (x,x)
                    self.replan_at = 0.0
                else:
                    turn = clamp(3*err,-1.55,1.55)
                    return self.motion(state,surface,speed-turn,speed+turn)

        tolerance = .010 if self.narrow else .018
        while self.path and hypot(self.path[0][0]-x,self.path[0][1]-y) <= tolerance:
            self.path.pop(0)
        if not self.path and hypot(self.target[0]-x,self.target[1]-y)<.035:
            self.completed_detours += 1
            self.active, self.target = None,None
            self.side = 0
            self.phase = "suivi"
            return self.update(surface,pose,front,grounds,now)
        if not self.path:
            if now < self.replan_at:
                self.phase = "bloque"
                return self.motion("AUCUN PASSAGE LIBRE",surface)
            # If the preferred intermediate return point is in a different
            # reachable region or blocked by an offset obstacle, try a later
            # centreline point, including the finish, instead of forcing it.
            candidates = [self.target]
            if self.target != GOAL:
                candidates.append(GOAL)
            modes = ((False, ()), (True, (NARROW_CLEARANCE, NARROW_GRID, NARROW_TRACK_CLEARANCE)))
            for narrow, settings in modes:
                for target in candidates:
                    path = find_path((x,y),target,hazards,*settings)
                    if path:
                        self.target, self.path, self.narrow = target, path, narrow
                        break
                if self.path:
                    break
            self.replan_at = now + 1.0 if self.path else inf
            if not self.path:
                self.phase = "bloque"
                return self.motion("AUCUN PASSAGE LIBRE",surface)
            peak_y = max((p[1] for p in self.path),key=abs)
            self.side = 1 if peak_y >= 0 else -1
        dx,dy = self.path[0][0]-x,self.path[0][1]-y
        lo,hi = self.group_extent
        self.phase = "decale" if x < lo-.015 else "depasse" if x < hi+.069 else "retour"
        side = "GAUCHE" if self.side > 0 else "DROITE"
        label = (f"CONTOURNEMENT {side} - {self.active}" if self.phase=="decale" else
                 f"DEPASSEMENT {self.active}" if self.phase=="depasse" else "RETOUR SUR LA PISTE")
        err = angular_error(atan2(dy,dx),yaw)
        heading_limit = .115 if self.narrow else .18
        if abs(err) > heading_limit:
            steer = clamp(5.5*err,-4.0 if self.narrow else -4.6,4.0 if self.narrow else 4.6)
            return self.motion(label,surface,-steer,steer)
        look = min(.040 if self.narrow else .055,hypot(dx,dy))
        ahead = (x+look*cos(yaw),y+look*sin(yaw))
        track = NARROW_TRACK_CLEARANCE if self.narrow else TRACK_CLEARANCE
        if front < (.032 if self.narrow else .075) or not segment_clear((x,y),ahead,hazards,track):
            self.sensor_hold += 1
            if self.sensor_hold >= 12:
                self.path.clear()
                self.replan_at = now+.25
                self.sensor_hold = 0
            return self.motion("VERIFICATION DU PASSAGE",surface)
        self.sensor_hold = 0
        speed = clamp(16*hypot(dx,dy),.70 if self.narrow else 1.0,3.0 if self.narrow else 4.3)
        steer = clamp(5*err,-1.5,1.5)
        return self.motion(label,surface,speed-steer,speed+steer)
