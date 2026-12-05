"""Design composers: object-level knowledge built only from generic feature generators.

A composer contributes (1) keywords used to recognise the request, (2)
requirement vocabulary, (3) explicit/inferred parameter defaults, and (4) a
``build`` that places components using reusable generators. Composers never
contain mesh data or opaque geometry; everything they emit is native,
editable feature history.
"""
from . import toilet, enclosure, vise, linkage, fume_extractor

REGISTRY = {'toilet': toilet, 'vise': vise, 'linkage': linkage, 'fume_extractor': fume_extractor,
            'enclosure': enclosure}


def register(name, module):
    REGISTRY[name] = module
