from rest_framework.exceptions import ValidationError


def int_param(request, name, required=False):
    """쿼리 파라미터를 정수로 읽는다. 숫자가 아니면 500 대신 400."""
    raw = request.query_params.get(name)
    if raw in (None, ""):
        if required:
            raise ValidationError({name: "필수 값입니다."})
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise ValidationError({name: "숫자여야 합니다."})
