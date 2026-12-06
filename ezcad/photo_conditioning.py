"""In-memory, aspect-preserving preparation of temporary neural inputs."""
import hashlib
import io
import math
from PIL import Image, ImageOps


def prepare_photo_input(raw, foreground_ratio=.85, remove_background=True):
    if type(remove_background) is not bool:
        raise ValueError('Background removal must be enabled or disabled')
    if type(foreground_ratio) not in (int,float) or not math.isfinite(foreground_ratio) or not .55 <= foreground_ratio <= .85:
        raise ValueError('Foreground framing must be between 55 and 85 percent')
    digest = lambda data: hashlib.sha256(data).hexdigest()
    with Image.open(io.BytesIO(raw)) as source:
        orientation = source.getexif().get(274,1)
        oriented = ImageOps.exif_transpose(source)
        rgba = oriented.convert('RGBA')
        alpha = rgba.getchannel('A')
        amin,amax=alpha.getextrema()
        if amax==0:raise ValueError('Transparent image has no visible foreground')
        # An alpha channel alone does not prove it separates the subject.
        # Uniform translucency and full-canvas weak opacity need the normal
        # background-removal path instead of bypassing segmentation.
        masked = amin < max(1,math.ceil(amax*.08))
        ambiguous_alpha = not masked and (amin,amax)!=(255,255)
        receipt = {'source_sha256':digest(raw), 'original_unchanged':True,
                   'source_dimensions':list(source.size), 'oriented_dimensions':list(oriented.size),
                   'exif_orientation_applied':orientation in (2,3,4,5,6,7,8),
                   'alpha_does_not_separate_foreground':ambiguous_alpha}
        if masked:
            # A single barely visible pixel can inflate getbbox() to the
            # whole source canvas and starve the actual object of model pixels.
            # Use a high-confidence core, preserving all substantially visible
            # components and a small low-opacity antialiasing margin.
            original_bounds = alpha.getbbox()
            if original_bounds is None: raise ValueError('Transparent image has no visible foreground')
            peak = alpha.getextrema()[1]
            threshold = max(1, math.ceil(peak * .08))
            core = alpha.point(lambda v: 255 if v >= threshold else 0).getbbox()
            if core is None: raise ValueError('Transparent image has no visible foreground')
            margin = max(2, math.ceil(max(core[2]-core[0],core[3]-core[1])*.02))
            bounds = (max(original_bounds[0],core[0]-margin),
                      max(original_bounds[1],core[1]-margin),
                      min(original_bounds[2],core[2]+margin),
                      min(original_bounds[3],core[3]+margin))
            foreground = rgba.crop(bounds)
            receipt.update(alpha_core_threshold=threshold,alpha_original_bounds_px=list(original_bounds),
                           alpha_core_bounds_px=list(core),alpha_crop_margin_px=margin,
                           alpha_faint_extent_trimmed=bounds!=original_bounds)
            foreground.thumbnail((870,870),Image.Resampling.LANCZOS)
            side = math.ceil(max(foreground.size)/foreground_ratio)
            canvas = Image.new('RGB',(side,side),(128,128,128))
            canvas.paste(foreground,((side-foreground.width)//2,(side-foreground.height)//2),foreground.getchannel('A'))
            receipt.update(method='supplied_alpha_on_gray',foreground_ratio=foreground_ratio,
                           foreground_bounds_px=list(bounds), content_dimensions=list(foreground.size),
                           requires_background_removal=False)
        elif remove_background:
            receipt.update(method='original_rgb',requires_background_removal=True)
            if receipt['exif_orientation_applied'] or ambiguous_alpha:
                canvas = oriented.convert('RGB')
                receipt['method']='exif_oriented_rgb' if receipt['exif_orientation_applied'] else 'unsegmented_alpha_to_rgb'
            else:
                receipt.update(inference_sha256=digest(raw),inference_dimensions=list(source.size))
                return raw,receipt
        else:
            content=oriented.convert('RGB')
            content.thumbnail((1024,1024),Image.Resampling.LANCZOS)
            side=max(content.size)
            canvas=Image.new('RGB',(side,side),(128,128,128))
            canvas.paste(content,((side-content.width)//2,(side-content.height)//2))
            receipt.update(method='aspect_preserved_rgb',requires_background_removal=False,
                           content_dimensions=list(content.size),foreground_ratio_applied=False)
        out=io.BytesIO();canvas.save(out,format='PNG');data=out.getvalue()
        receipt.update(inference_sha256=digest(data),inference_dimensions=list(canvas.size))
        return data,receipt
