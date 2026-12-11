"""Bounded, decoded and re-encoded private profile photos."""
import base64, binascii, warnings
from io import BytesIO
from PIL import Image, ImageOps
from fastapi import HTTPException

def photo_bytes(value):
    if value is None or value == '': return None
    try:
        if len(value)>1400000: raise ValueError()
        raw=base64.b64decode(value,validate=True)
        if len(raw)>1048576: raise ValueError()
        with warnings.catch_warnings():
            warnings.simplefilter('error',Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw)) as im:
                if im.format not in ('JPEG','PNG','WEBP') or im.width*im.height>16000000: raise ValueError()
                im=ImageOps.fit(ImageOps.exif_transpose(im).convert('RGB'),(256,256))
                out=BytesIO(); im.save(out,'JPEG',quality=88); return out.getvalue()
    except (ValueError,OSError,binascii.Error,Image.DecompressionBombError,Image.DecompressionBombWarning):
        raise HTTPException(422,'Geçerli JPEG, PNG veya WebP fotoğrafı seçin (en fazla 1 MB).')

def legacy_theme(value):
    return value if value in ('mint','rose','sky') else 'mint'
