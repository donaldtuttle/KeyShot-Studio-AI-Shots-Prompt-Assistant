"""Seeded mountain relief from ridged gradient noise."""

import numpy as np

TAU = 2 * np.pi
CELLS = 256


def _noise(x, y, angle):
    """Gradient noise and its x and y slopes, from one gradient angle per cell."""
    i, j = np.floor(x).astype(int), np.floor(y).astype(int)
    u, v = x - i, y - j

    def corner(a, b):
        t = angle[(j + b) % CELLS, (i + a) % CELLS]
        gx, gy = np.cos(t), np.sin(t)
        return np.stack([gx * (u - a) + gy * (v - b), gx, gy])

    # Quintic blending keeps slopes continuous across cell borders.
    su, sv = (t**3 * (t * (t * 6 - 15) + 10) for t in (u, v))
    du, dv = (30 * t**2 * (t - 1) ** 2 for t in (u, v))
    p, q, r, s = corner(0, 0), corner(1, 0), corner(0, 1), corner(1, 1)
    twist = p - q - r + s
    out = p + su * (q - p) + sv * (r - p) + su * sv * twist
    out[1] += du * (q[0] - p[0] + sv * twist[0])
    out[2] += dv * (r[0] - p[0] + su * twist[0])
    return out


def terrain(x, y, seed, phase=0.0):
    """Return heights for square grids x and y spanning -1..1.

    Each octave has its own rotation, so no direction repeats. Octaves add less
    where the ground is already steep, which leaves smoother valleys and clear
    ridgelines. Phase turns the gradients and loops every 2 pi.
    """
    rng = np.random.default_rng(seed)

    def layer(x, y, scale):
        spin = rng.choice([-1, 1], (CELLS, CELLS))
        angle = rng.uniform(0, TAU, (CELLS, CELLS)) + phase * spin
        turn, (ox, oy) = rng.uniform(0, TAU), rng.uniform(0, CELLS, 2)
        c, s = np.cos(turn), np.sin(turn)
        value, gx, gy = _noise(
            scale * (c * x - s * y) + ox, scale * (s * x + c * y) + oy, angle
        )
        return value, c * gx + s * gy, c * gy - s * gx

    # Bend the coordinates slightly so ridges wander.
    bend_x, bend_y = layer(x, y, 1.6)[0], layer(x, y, 1.6)[0]
    x, y = x + 0.12 * bend_x, y + 0.12 * bend_y

    # Stop before a noise cell spans fewer than about three vertices.
    octaves = max(1, int(np.log2(max(len(x), 8) / 7.2)) + 1)
    z = slope_x = slope_y = 0
    for i in range(octaves):
        value, gx, gy = layer(x, y, 1.2 * 2**i)
        size = np.sqrt(value**2 + 0.004)
        ridge = 0.25 - 0.8 * size
        keep = 0.5**i / (1 + slope_x**2 + slope_y**2)
        z = z + keep * ridge
        # Slopes are per octave cell: 0.5**i in height cancels 2**i in frequency.
        slope_x = slope_x - 0.8 * value / size * gx
        slope_y = slope_y - 0.8 * value / size * gy
    return z
