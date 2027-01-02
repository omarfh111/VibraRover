#pragma once
#include <stdint.h>
#include <stdio.h>
#include <string.h>
// PARSER_BEGIN
namespace Rover {
struct Frame {
  uint32_t us, pwm, mm, inference, total;
  char soil[9], state[9];
  int8_t approach;
};
bool number(const char *s, uint32_t limit, uint32_t &out) {
  if (!*s) return false;
  uint32_t val=0;
  for (;*s;++s) {
    if (*s<'0'||*s>'9') return false;
    unsigned d=*s-'0';
    if (val>(limit-d)/10) return false;
    val=val*10+d;
  }
  out=val;
  return true;
}
bool parse(char *s, Frame &f) {
  char *p[8]={s};
  for (int i=1;i<8;++i) {
    char *q=strchr(p[i-1],',');
    if (!q) return false;
    *q=0; p[i]=q+1;
  }
  if (strcmp(p[0],"S") || !number(p[1],UINT32_MAX,f.us) ||
      !number(p[3],255,f.pwm) || !number(p[4],4140,f.mm) ||
      !number(p[5],65535,f.inference) || !number(p[6],65535,f.total)) return false;
  if (strcmp(p[2],"LISSE") && strcmp(p[2],"RUGUEUX") &&
      strcmp(p[2],"SOUPLE") && strcmp(p[2],"AUTRE")) return false;
  if (strcmp(p[7],"ROULE") && strcmp(p[7],"IMU") &&
      strcmp(p[7],"ECHO") && strcmp(p[7],"OBSTACLE")) return false;
  bool rolling=!strcmp(p[7],"ROULE");
  if (rolling!=(f.pwm!=0) || (rolling && f.mm<=200)) return false;
  f.approach=-1; strcpy(f.soil,p[2]); strcpy(f.state,p[7]);
  return true;
}
struct Reader {
  char line[80];
  unsigned n=0;
  bool drop=false, companion=false;
  uint32_t modelTime=0;
  int8_t hint=-1;
  bool readModel() {
    if (strncmp(line,"M,",2)) return false;
    char *end=strchr(line+2,',');
    if (!end) return false;
    *end++=0;
    if (!number(line+2,UINT32_MAX,modelTime)) return false;
    if (!strcmp(end,"APPROCHE")) hint=1;
    else if (!strcmp(end,"STABLE")) hint=0;
    else return false;
    return true;
  }
  bool push(int c, Frame &out) {
    companion=false;
    if (c=='\n') {
      line[n]=0; companion=!drop && readModel();
      bool ok=!drop && !companion && parse(line,out);
      n=0; drop=false; return ok;
    }
    if (c!='\r') {
      if (c<32 || c>126 || n>=sizeof(line)-1) drop=true;
      else if (!drop) line[n++]=(char)c;
    }
    return false;
  }
};
struct Record {
  Frame f;
  uint32_t arrival, seq;
  bool set;
};
void render(const Record &r, uint32_t now, char *dst, size_t len, bool demo) {
  const uint32_t age=now-r.arrival;
  const char *src=demo?"DEMO":"UNO";
  if (!r.set || age>1000) {
    snprintf(dst,len,"{\"source\":\"%s\",\"live\":false}",src);
    return;
  }
  const Frame &f=r.f;
  snprintf(dst,len,"{\"source\":\"%s\",\"live\":true,\"seq\":%lu,\"age_ms\":%lu,"
    "\"t_us\":%lu,\"sol\":\"%s\",\"pwm\":%lu,\"mm\":%lu,\"infer_us\":%lu,"
    "\"ech_to_pwm_us\":%lu,\"etat\":\"%s\",\"approche\":%s}",src,(unsigned long)r.seq,
    (unsigned long)age,(unsigned long)f.us,f.soil,(unsigned long)f.pwm,
    (unsigned long)f.mm,(unsigned long)f.inference,(unsigned long)f.total,f.state, f.approach==1?"true":f.approach==0?"false":"null");
}
}
// PARSER_END

#ifdef ARDUINO
const char PANEL[] PROGMEM = R"VRHTML(
<!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Damacia · VibraRover</title>
<style>
*{box-sizing:border-box}body{background:#0b161d;color:#f6fbff;font:16px system-ui;margin:0 auto;max-width:960px;padding:4vw}header,section,footer{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}header{border-bottom:1px solid #34505a;padding-bottom:20px}header b{letter-spacing:.12em}em{font-style:normal;color:#75e1c6}small,footer,p,label{color:#a6bdc9}h1{font-size:clamp(2rem,7vw,4.2rem);letter-spacing:-.04em;margin:28px 0 18px}
article{flex:1 1 180px;background:#162932;padding:22px;border-radius:14px}strong{display:block;font-size:1.7rem;margin-top:12px;font-variant-numeric:tabular-nums}footer{margin:20px 0 40px;font-size:.9rem}form{display:flex;flex-wrap:wrap;gap:10px;margin-top:12px}input,button{font:inherit;border-radius:8px;padding:12px;border:0}input{flex:1;min-width:0;background:#eef5f7}button{font-weight:bold;cursor:pointer;background:#7ce8c4;color:#112d30}button+button{background:#304853;color:white}img{max-width:100%;border-radius:12px}p{font-size:.9rem}
</style>
<header><b>VIBRA<em>ROVER</em> / Damacia</b><small id="mode">Télémétrie</small></header>
<h1 id="etat">Connexion…</h1>
<section><article>Distance avant<strong id="mm">—</strong></article><article>Sol estimé<strong id="sol">—</strong></article><article>PWM / 255<strong id="pwm">—</strong></article></section>
<footer><span id="stats">En attente de l’Uno</span><span>Arrêt ≤ 20 cm · Reprise ≥ 23 cm</span></footer>
<label for="url">IP Webcam · Vidéo facultative sur le réseau local</label>
<form id="camera"><input id="url" type="url" placeholder="http://192.168.4.3:8080/video" required><button>Afficher</button><button type="button" id="closecam">Couper</button></form>
<p id="note">Le navigateur lit directement les images. La caméra ne commande pas les moteurs.</p><img hidden id="feed" alt="Piste">
<script>
const by=id=>document.getElementById(id);
function show(d){
 const ok=!!d.live;
 by('mode').textContent=d.source==='DEMO'?'DÉMO · UART simulé':d.source==='UNO'?'Uno R3 · ESP32':'ESP32 hors ligne';
 by('etat').textContent=ok?({ROULE:'En marche',OBSTACLE:'Arrêt · obstacle',ECHO:'Arrêt · écho absent',IMU:'Arrêt · IMU'}[d.etat]):'Données indisponibles';
 by('etat').style.color=ok&&d.etat==='ROULE'?'#75e1c6':'#ffb77c';
 by('mm').textContent=ok&&d.mm?(d.mm/10).toFixed(1)+' cm':'—';
 by('sol').textContent=ok&&d.etat==='ROULE'?d.sol:'—';
 by('pwm').textContent=ok?d.pwm:'—';
 by('stats').textContent=ok?'Trame '+d.seq+' · âge UART '+d.age_ms+' ms'+(d.approche===true?' · Approche détectée':''):'Vérifiez la liaison et le mode S';
}
async function refresh(){
 const ctrl=new AbortController(), timeout=setTimeout(()=>ctrl.abort(),1800);
 try{const r=await fetch('/status',{cache:'no-store',signal:ctrl.signal});if(!r.ok)throw Error();show(await r.json())}
 catch(e){show({})}finally{clearTimeout(timeout);setTimeout(refresh,350)}
}
refresh();
const img=by('feed'),note=by('note');
by('camera').onsubmit=e=>{
 e.preventDefault();
 try{const u=new URL(by('url').value.trim());
 const a=u.hostname.split('.').map(Number);
 if(!['http:','https:'].includes(u.protocol)||u.username||u.password||a.length!==4||!a.every(Number.isInteger)||!(a[0]===10||(a[0]===192&&a[1]===168)||(a[0]===172&&a[1]>=16&&a[1]<=31)))throw Error();
 if(u.pathname==='/')u.pathname='/video';
 img.referrerPolicy='no-referrer';img.src=u.href;img.hidden=false;note.textContent='Vidéo directe · aucune commande moteur';
 }catch{note.textContent='Utilisez une adresse IPv4 privée sans identifiants.'}
};
img.onerror=()=>{note.textContent='Flux indisponible. Vérifiez le serveur Android et /video.'};
by('closecam').onclick=()=>{img.hidden=true;img.removeAttribute('src');note.textContent='Vidéo coupée.'};
</script></html>

)VRHTML";

#endif
