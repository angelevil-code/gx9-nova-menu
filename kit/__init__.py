"""NOVA-GX9 port kit.

Modules
-------
upd      UPD container model (parse / verify / decrypt) for Venus encMode=3
aes5     5-round AES-128-CBC, the encMode=3 partition cipher
memplan  where a NOVA payload may live inside the GX9 memory map
mapgen   cross-image function matcher  (GX80 symbols -> GX9 addresses)
gensdk   turn an address map into a C SDK header (unresolved symbols #error)
"""

__all__ = ["upd", "aes5", "memplan", "mapgen", "gensdk"]
