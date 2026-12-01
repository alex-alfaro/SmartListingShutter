"""External inference failures suitable for display at the capture station."""


class ProviderError(ValueError):
    """A provider diagnostic that can be included in a draft job result."""
