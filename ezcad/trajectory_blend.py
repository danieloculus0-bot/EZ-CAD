"""Rounded joint-space quintic Bezier pieces with conservative derivative bounds."""
import math
import numpy as np


def pieces(points, fraction):
    # Remove coincident waypoints; trim at most one quarter of each adjacent
    # segment. Every control point lies on the original segments or inside
    # the corner triangle, hence inside the original coordinate bounds.
    p=[np.array(points[0],float)]
    for q in points[1:]:
        if not np.array_equal(q,p[-1]):p.append(np.array(q,float))
    if len(p)<2:raise ValueError('Trajectory contains no movement')
    knots=[(p[0],np.zeros_like(p[0]))]
    for a,b,c in zip(p,p[1:],p[2:]):
        incoming=fraction*(b-a);outgoing=fraction*(c-b)
        knots.extend([(b-incoming,incoming*.5),(b+outgoing,outgoing*.5)])
    knots.append((p[-1],np.zeros_like(p[-1])))
    return [np.array([a,a+v/5,a+2*v/5,b-2*w/5,b-w/5,b]) for (a,v),(b,w) in zip(knots,knots[1:])]


def derivatives(control):
    d1=5*np.diff(control,axis=0);d2=4*np.diff(d1,axis=0);d3=3*np.diff(d2,axis=0)
    return d1,d2,d3


def bounds(control):
    return [np.max(np.abs(d),axis=0) for d in derivatives(control)]


def bernstein(control,u):
    n=len(control)-1
    return sum(math.comb(n,i)*u**i*(1-u)**(n-i)*p for i,p in enumerate(control))


def sample(control,u,duration):
    # Clamp only floating point roundoff outside the Bezier convex hull.
    p=np.clip(bernstein(control,u),control.min(axis=0),control.max(axis=0))
    return (p,*[bernstein(d,u)/duration**i for i,d in enumerate(derivatives(control),1)])
