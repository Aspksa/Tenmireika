"""Structured evidence for conflicts between confirmed canon and proposed facts."""

from scene_memory import fact_fields


def canon_conflicts(canon, facts, slot):
    """Match the current confirmed version of each fact; never cite draft sources.

    Canon is the saved books.state() canon mapping, not a reconstruction from the
    manuscript. Passing books.slot keeps normalization aligned with acceptance.
    """
    latest = {
        slot(label): (label, row)
        for label, row in sorted(canon.items(), key=lambda item: item[1]['part_id'])
    }
    result = []
    for label, value in facts.items():
        match = latest.get(slot(label))
        if not match:
            continue
        before_label, before_row = match
        before_type = fact_fields(before_label)[1]
        after_type = fact_fields(label)[1]
        if before_type in ('known', 'unknown') and before_type != after_type:
            kind = 'knowledge'
        elif before_row['value'] != value:
            kind = 'value'
        else:
            continue
        result.append(dict(
            key=label,
            before=dict(key=before_label, value=before_row['value'], partId=before_row['part_id']),
            after=dict(key=label, value=value),
            kind=kind,
        ))
    return result
