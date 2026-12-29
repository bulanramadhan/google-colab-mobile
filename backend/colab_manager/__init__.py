"""Platform-neutral shared backend package for Google Colab Manager."""

__version__ = "0.1.0"

from colab_manager.core.errors import BackendError, ErrorCode

__all__ = ["BackendError", "ErrorCode", "__version__"]
