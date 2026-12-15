import os
from PIL import Image, ImageDraw

S = 512
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((24, 60, 440, 420), 40, fill=(26, 110, 52), outline=(16, 70, 34), width=10)
cu = (232, 180, 60)
for a, b in (((90, 140), (230, 140)), ((230, 140), (300, 210)), ((90, 340), (220, 340)), ((300, 210), (380, 210)),
             ((150, 240), (150, 340))):
    d.line((a, b), fill=cu, width=18)
for x, y in ((90, 140), (90, 340), (150, 240), (380, 210), (220, 340), (300, 300), (360, 360)):
    d.ellipse((x - 22, y - 22, x + 22, y + 22), fill=cu)
    d.ellipse((x - 8, y - 8, x + 8, y + 8), fill=(20, 40, 25))
# lupa
d.ellipse((250, 230, 450, 430), fill=(180, 225, 255, 90), outline=(235, 240, 245), width=26)
d.line(((430, 410), (495, 475)), fill=(235, 240, 245), width=44)
d.line(((430, 410), (495, 475)), fill=(60, 70, 80), width=20)
out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "revpcb", "revpcb.ico")
img.save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
img.resize((256, 256), Image.LANCZOS).save(out.replace(".ico", "_preview.png"))
print(out)
