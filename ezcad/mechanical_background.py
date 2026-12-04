"""Color-distance foreground extraction for isolated mechanical photographs."""
import math
import numpy as np


def color_mask(rgba, threshold=None):
    # RGB distance is normalized to the existing 0–255 threshold domain.
    rgb=rgba[:,:,:3].astype(np.float32)
    alpha=rgba[:,:,3:4].astype(np.float32)/255
    border=np.concatenate((rgb[0],rgb[-1],rgb[:,0],rgb[:,-1]))
    background=np.median(border,axis=0)
    deviation=np.linalg.norm(border-background,axis=1)/math.sqrt(3)
    noise=float(np.percentile(deviation,95))
    if noise>12:
        raise ValueError('Background color is not uniform; isolate subject or select explicit dark/light mode')
    used=float(threshold) if threshold is not None else max(12.,3*noise+5.)
    composite=rgb*alpha+background*(1-alpha)
    distance=np.linalg.norm(composite-background,axis=2)/math.sqrt(3)
    return used,(distance>used).astype(np.uint8)*255,background.tolist()
