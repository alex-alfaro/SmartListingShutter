"""Normalize stale runtime settings before importing network clients."""

import logging
import os
from pathlib import Path


def configure_certificate_environment():
    """Use default CAs for a missing file; preserve existing custom bundles.

    Changes only this process. Permission errors and malformed bundles remain
    errors rather than silently overriding an existing trust configuration.
    """
    certificate_file = os.environ.get("SSL_CERT_FILE")
    if certificate_file is None:
        return
    try:
        if not certificate_file:
            raise FileNotFoundError
        Path(certificate_file).stat()
    except FileNotFoundError:
        del os.environ["SSL_CERT_FILE"]
        logging.getLogger(__name__).warning(
            "Ignoring SSL_CERT_FILE because its file is missing; "
            "using default trusted certificates. TLS verification remains enabled."
        )
