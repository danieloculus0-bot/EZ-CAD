"""Conservative dimension-line hypotheses from OCR boxes and raster line segments."""
import math


def associate(candidates, segments):
    """Segments are [x1,y1,x2,y2] in source pixels; never certify endpoints."""
    if len(candidates)>128 or len(segments)>512:
        raise ValueError("Association budget exceeded")
    lines=[]
    for s in segments:
        if len(s)!=4 or any(not math.isfinite(v) for v in s):
            raise ValueError("Invalid segment")
        x,y,X,Y=map(float,s)
        length=math.hypot(X-x,Y-y)
        if length>=8:
            lines.append((x,y,X,Y,length))
    result=[]
    for c in candidates:
        x,y,X,Y=c["bbox_px"]
        cx,cy=(x+X)/2,(y+Y)/2
        h=max(4,min(X-x,Y-y))
        options=[]
        if c["kind"]=="linear":
            for a,b,d,e,L in lines:
                ux,uy=(d-a)/L,(e-b)/L
                t=(cx-a)*ux+(cy-b)*uy
                offset=abs((cx-a)*uy-(cy-b)*ux)
                if not .1*L<=t<=.9*L or offset>4*h or L<2*h:
                    continue
                # Require perpendicular extension evidence near both ends.
                extensions=[]
                for px,py in ((a,b),(d,e)):
                    hits=[]
                    for i,j,k,l,M in lines:
                        vx,vy=(k-i)/M,(l-j)/M
                        if abs(ux*vx+uy*vy)>.25:
                            continue
                        q=(px-i)*vx+(py-j)*vy
                        dist=abs((px-i)*vy-(py-j)*vx)
                        if -3<=q<=M+3 and dist<=3:
                            hits.append((i,j,k,l))
                    extensions.append(hits)
                if not all(extensions):
                    continue
                score=offset/h+abs(t/L-.5)
                options.append({"line_px":[a,b,d,e],"extension_candidates":extensions,"score":score})
        options.sort(key=lambda o:o["score"])
        status="unmatched"
        if options:
            status="ambiguous" if len(options)>1 and options[1]["score"]-options[0]["score"]<.5 else "candidate"
        result.append({"dimension_id":c["id"],"status":status,"line_candidates":options[:5],"review_required":True})
    return result


def inspect_lines(raw,candidates):
    """Detect bounded straight-line evidence, masking OCR text before Hough."""
    import cv2
    import numpy as np
    from PIL import Image
    import io
    with Image.open(io.BytesIO(raw)) as im:
        if not 0<im.width*im.height<=12_000_000:
            raise ValueError("Image exceeds association budget")
        gray=np.array(im.convert("L"))
    edges=cv2.Canny(gray,50,150)
    for c in candidates:
        x,y,X,Y=c["bbox_px"]
        edges[max(0,y-2):Y+2,max(0,x-2):X+2]=0
    found=cv2.HoughLinesP(edges,1,np.pi/180,20,minLineLength=12,maxLineGap=5)
    segments=[] if found is None else found.reshape(-1,4).tolist()
    segments.sort(key=lambda s:math.hypot(s[2]-s[0],s[3]-s[1]),reverse=True)
    return associate(candidates,segments[:512])
