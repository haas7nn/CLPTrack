"""Small helpers for showing a score on a page."""
from django import template

from risk.scoring import INDICATOR_LABELS

register = template.Library()


@register.filter
def indicator_label(name):
    """The plain name of an indicator, for example No recent meeting instead of supervision."""
    return INDICATOR_LABELS.get(name, name.capitalize())


@register.filter
def by_points(breakdown):
    """The indicators of a score, the one that added the most points first."""
    return sorted(breakdown.items(), key=lambda item: item[1]["points"], reverse=True)
