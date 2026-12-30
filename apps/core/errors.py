from rest_framework.views import exception_handler as drf_exception_handler


def exception_handler(exc, context):
    """Structured error envelope: {error: {code, message, details, request_id}}."""
    response = drf_exception_handler(exc, context)
    if response is None:
        return None
    request = context.get("request")
    detail = response.data
    message = "Request failed."
    details = detail
    if isinstance(detail, dict) and set(detail) == {"detail"}:
        message = str(detail["detail"])
        details = {}
    code = getattr(exc, "default_code", exc.__class__.__name__.lower())
    response.data = {"error": {
        "code": code,
        "message": message,
        "details": details,
        "request_id": getattr(request, "request_id", None),
    }}
    return response
