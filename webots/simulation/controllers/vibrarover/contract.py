"""Data contract shared by the standalone Kaggle notebook and Webots."""
from math import cos, fsum, pi, sin, sqrt

CLASSES = ("lisse", "rugueux", "souple", "autre")
SAMPLE_HZ = 100
SAMPLE_MS = 10
WINDOW_SAMPLES = 50
STRIDE_SAMPLES = 10
FEATURE_NAMES = tuple(
    f"{axis}_{stat}" for axis in ("ax", "ay", "az")
    for stat in ("std", "amplitude", "mean_abs_delta")
) + ("wheel_speed_mean_mps",)


def featurize(samples):
    """Rows are ax, ay, az in m/s² and mean wheel speed in m/s."""
    if len(samples) != WINDOW_SAMPLES:
        raise ValueError(f"Expected {WINDOW_SAMPLES} samples, got {len(samples)}")
    features = []
    for axis in range(3):
        values = [float(row[axis]) for row in samples]
        mean = fsum(values) / len(values)
        std = sqrt(fsum((v - mean) ** 2 for v in values) / len(values))
        amplitude = max(values) - min(values)
        mean_delta = fsum(abs(b - a) for a, b in zip(values, values[1:])) / (len(values) - 1)
        features.extend((std, amplitude, mean_delta))
    features.append(fsum(float(row[3]) for row in samples) / len(samples))
    return features


def synthetic_sample(surface, sample_index, speed_mps, rng, style=1.0):
    """Procedural test signal, not a physics or MPU-6050 model."""
    gains, frequency_mix = {
        "lisse": ((0.055, 0.042, 0.10), (9.0, 18.0)),
        "rugueux": ((0.22, 0.17, 0.60), (19.0, 32.0)),
        "souple": ((0.16, 0.12, 0.30), (3.2, 6.8)),
        "autre": ((0.43, 0.31, 0.42), (6.0, 13.0)),
    }[surface]
    t = sample_index / SAMPLE_HZ
    speed_factor = 0.72 + 2.2 * min(abs(speed_mps), 0.30)
    axes = []
    for axis, gain0 in enumerate(gains):
        gain = gain0 * speed_factor * style
        slow, fast = frequency_mix
        signal = (
            0.55 * sin(2 * pi * (slow + 0.25 * axis) * t + axis)
            + 0.27 * cos(2 * pi * (fast - 0.4 * axis) * t + axis)
            + 0.40 * rng.gauss(0.0, 1.0)
        )
        shock = (1.5 * gain if surface == "autre" and sample_index % 27 == 0 else 0.0)
        axes.append(gain * signal + shock + (9.81 if axis == 2 else 0.0))
    return (*axes, speed_mps)
