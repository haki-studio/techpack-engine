import sys
from pypdf import PdfReader, PdfWriter
src, dst, maxpx, q = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
w = PdfWriter(clone_from=src)
for page in w.pages:
    for img in page.images:
        im = img.image
        if max(im.size) > maxpx:
            im.thumbnail((maxpx, maxpx))
        img.replace(im.convert("RGB"), quality=q)
try: w.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)        # pypdf >= 5.x names
except TypeError: w.compress_identical_objects(remove_identicals=True, remove_orphans=True)  # older pypdf
w.write(dst)
