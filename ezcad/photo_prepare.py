"""Explicitly derived, source-preserving TripoSR foreground preparation."""
import hashlib
import io
import math
from PIL import Image, ImageOps


def sha(data):
    return hashlib.sha256(data).hexdigest()


def prepare(raw, *, mode='alpha', mask=None, foreground_ratio=.85):
    """Return a separate gray-background square PNG and an auditable receipt.

    Alpha and supplied masks isolate foreground; framed mode assumes that the
    complete image already shows the desired subject. No generative retouch.
    """
    from .generation import image_info
    image_info(raw)
    if mode not in ('alpha','mask','framed'):
        raise ValueError('Unknown image preparation mode')
    if not isinstance(foreground_ratio,(int,float)) or not .5<=foreground_ratio<=.95:
        raise ValueError('Foreground ratio must be between 0.5 and 0.95')
    with Image.open(io.BytesIO(raw)) as source:
        image=ImageOps.exif_transpose(source).convert('RGBA')
    if mode=='mask':
        if mask is None:raise ValueError('An explicit foreground mask is required')
        image_info(mask)
        with Image.open(io.BytesIO(mask)) as source_mask:
            alpha=ImageOps.exif_transpose(source_mask).convert('L')
        if alpha.size!=image.size:raise ValueError('Mask dimensions must match oriented source')
        image.putalpha(alpha)
    elif mode=='alpha':
        alpha=image.getchannel('A')
        if alpha.getextrema()[0]==255:raise ValueError('No transparent foreground mask; use isolated image or explicit mask')
    else:
        alpha=Image.new('L',image.size,255)
    visible=alpha.point(lambda a:255 if a>=16 else 0)
    bounds=visible.getbbox()
    if bounds is None:raise ValueError('No visible foreground')
    w,h=bounds[2]-bounds[0],bounds[3]-bounds[1]
    if min(w,h)<8:raise ValueError('Foreground is too small')
    crop=image.crop(bounds)
    # Composite before resizing to prevent invisible RGB colors bleeding into edges.
    rgb=Image.new('RGB',crop.size,(128,128,128))
    rgb.paste(crop.convert('RGB'),mask=crop.getchannel('A'))
    size=512
    scale=round(size*foreground_ratio)/max(w,h)
    dims=(max(1,round(w*scale)),max(1,round(h*scale)))
    canvas=Image.new('RGB',(size,size),(128,128,128))
    canvas.paste(rgb.resize(dims,Image.Resampling.LANCZOS),((size-dims[0])//2,(size-dims[1])//2))
    stream=io.BytesIO();canvas.save(stream,format='PNG');out=stream.getvalue()
    return out,{'schema':'ezcad.photo-preparation.v1','mode':mode,
                'source_sha256':sha(raw),'prepared_sha256':sha(out),
                'mask_sha256':sha(mask) if mask is not None else None,
                'oriented_source_dimensions':list(image.size),'foreground_bounds_px':list(bounds),
                'foreground_ratio':foreground_ratio,'output_dimensions':[size,size],
                'background_rgb':[128,128,128],
                'original_modified':False,'generative_retouch':False,
                'segmentation_quality_verified':False}
