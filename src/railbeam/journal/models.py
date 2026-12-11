"""Audit cursors and bounded summaries over immutable events."""

from ..wire import count, fields, key, need


ACTIONS = ('registration', 'seal', 'scale', 'calibrate', 'shade', 'stage', 'fit', 'eject',
           'mount', 'unmount', 'pulse')


def row_bounds(packet):
    fields(packet, ('rail',), ('after', 'limit', 'action', 'ref'))
    rail = key(packet['rail'], 'rail')
    lower = count(packet.get('after', 0), 'after', 0, 10**12)
    limit = count(packet.get('limit', 20), 'limit', 1, 100)
    kind = packet.get('action')
    ref = key(packet['ref'], 'ref') if 'ref' in packet else None
    need(kind is None or kind in ACTIONS, 'unknown journal action')
    return rail, lower, limit, kind, ref


def page(events, limit):
    cursor = events[limit - 1]['sequence'] if len(events) > limit else None
    return {'events': events[:limit], 'next_after': cursor}


def relative_span(payload):
    fields(payload, ('rail', 'first', 'last'))
    rail = key(payload['rail'], 'rail')
    first = count(payload['first'], 'first', 0, 10**12)
    last = count(payload['last'], 'last', first, 10**12)
    return rail, first, last


def digest_view(card):
    return {'rail': card['rail'], 'job': card['job'], 'layout': card['layout'], 'proof': card['proof'],
            'origin': card['source'], 'origin_proof': card['source_proof'], 'target_count': len(card['positions']['ticks']),
            'shadow_at_prepare': card['shadow_at_prepare']}


def transition_summary(events):
    last = {}
    for event in events:
        operation = event['action']
        last[operation] = {'sequence': event['sequence'], 'data': event['data']}
    return {'first_seen': events[0]['sequence'] if events else None, 'last_seen': events[-1]['sequence'] if events else None,
            'last_by_action': last}


def links_mark(receipt, linkage):
    pulse = receipt['pulse']
    return {'pulse': pulse, 'sequence': receipt['sequence'], 'job': receipt['job'], 'outcome': receipt['outcome'],
            'event_sequence': linkage['seq'] if linkage is not None else None}
