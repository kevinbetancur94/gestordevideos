"""Lista simple de dominios publicitarios (seguridad del prompt maestro).

No pretende ser un bloqueador completo: corta lo más repetido en sitios con
publicidad agresiva. Un dominio bloqueado incluye sus subdominios.
"""

AD_DOMAINS = frozenset(
    {
        "doubleclick.net",
        "googlesyndication.com",
        "googleadservices.com",
        "adnxs.com",
        "exoclick.com",
        "exosrv.com",
        "trafficjunky.net",
        "juicyads.com",
        "popads.net",
        "popcash.net",
        "propellerads.com",
        "adsterra.com",
        "clickadu.com",
        "hilltopads.net",
        "mgid.com",
        "taboola.com",
        "outbrain.com",
        "adcash.com",
        "revcontent.com",
        "ero-advertising.com",
        "tsyndicate.com",
        "realsrv.com",
    }
)


def is_ad_host(host: str) -> bool:
    """El host, o alguno de sus dominios padre, está en la lista."""
    parts = host.lower().strip(".").split(".")
    return any(".".join(parts[i:]) in AD_DOMAINS for i in range(len(parts)))
