"""Keep local definitions scoped to their own responsibility."""


def brief_unit(unit, units):
    if not unit:
        return False
    children = [u for u in units if u.get("parentUnitId") == unit["unitId"]]
    return not children and (
        unit.get("kind") == "DETAIL" or unit.get("dimensionId") == "basics"
    )
