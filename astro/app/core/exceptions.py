class AstroError(Exception):
    pass

class RouteError(AstroError):
    pass

class NoRoutesFoundError(RouteError):
    pass

class RouteParseError(RouteError):
    pass

class WeatherError(AstroError):
    pass

class WeatherFetchError(WeatherError):
    pass

class WeatherDataMissingError(WeatherError):
    pass

class GeocodingError(AstroError):
    pass

class ExplanationError(AstroError):
    pass

class QuotaExceededError(AstroError):
    pass

class ConfigurationError(AstroError):
    pass

class ValidationError(AstroError):
    pass


# Maps each error type to a stable (error_code, http_status) pair.
# Used by the HTTP exception handler and the background worker so error
# reporting is consistent across synchronous responses and job results.
ERROR_CODE_MAP = {
    NoRoutesFoundError: ("NO_ROUTES_FOUND", 422),
    RouteParseError: ("ROUTE_PARSE_ERROR", 502),
    RouteError: ("ROUTE_ERROR", 502),
    WeatherFetchError: ("WEATHER_FETCH_ERROR", 502),
    WeatherDataMissingError: ("WEATHER_DATA_MISSING", 502),
    WeatherError: ("WEATHER_ERROR", 502),
    GeocodingError: ("GEOCODING_ERROR", 502),
    ExplanationError: ("EXPLANATION_ERROR", 502),
    QuotaExceededError: ("QUOTA_EXCEEDED", 429),
    ConfigurationError: ("CONFIGURATION_ERROR", 500),
    ValidationError: ("VALIDATION_ERROR", 400),
}


def classify_error(exc: Exception) -> tuple[str, int]:
    """Resolve an exception to its (error_code, http_status), walking the MRO
    so subclasses inherit their base mapping. Unknown errors -> 500."""
    for klass in type(exc).__mro__:
        if klass in ERROR_CODE_MAP:
            return ERROR_CODE_MAP[klass]
    return ("INTERNAL_ERROR", 500)
