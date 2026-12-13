"""Calendar intervals for KG linear reasoning and reality checks."""


def interval_days(step_scale: str) -> int:
    value = step_scale.strip().lower()
    if value in ('每天', '一天', '每日', '1天', 'daily', 'one day', '1 day', 'un jour', 'quotidien'):
        return 1
    if value in ('每周', '一周', '每周一步', '1周', 'weekly', 'one week', '1 week', 'une semaine', 'hebdomadaire'):
        return 7
    raise ValueError('The check interval must be daily or weekly.')
