import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def scene(seed: int, w=1200, h=900) -> Image.Image:
    """Distinct photographic-like synthetic scene per seed."""
    rng = np.random.default_rng(seed)
    base = rng.integers(0, 255, (h // 30, w // 30, 3), dtype=np.uint8)
    im = Image.fromarray(base).resize((w, h), Image.Resampling.BICUBIC)
    d = ImageDraw.Draw(im)
    for _ in range(12):
        x, y = rng.integers(0, w - 100), rng.integers(0, h - 100)
        s = int(rng.integers(40, 260))
        col = tuple(int(c) for c in rng.integers(0, 255, 3))
        (d.ellipse if rng.random() < 0.5 else d.rectangle)([x, y, x + s, y + s * 0.7], fill=col)
    n = Image.fromarray(((rng.normal(0, 1, (h, w)) * 25) + 128).clip(0, 255).astype("uint8")).filter(
        ImageFilter.GaussianBlur(1))
    a = np.asarray(im).astype(float) + (np.asarray(n).astype(float)[..., None] - 128) * 0.6
    return Image.fromarray(a.clip(0, 255).astype("uint8"))


def reencode(im, q):
    import io
    b = io.BytesIO()
    im.save(b, "JPEG", quality=q)
    b.seek(0)
    return Image.open(b).convert("RGB")
