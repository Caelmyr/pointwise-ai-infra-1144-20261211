"""Capture fragments distinguish trusted sight marks from blank positions."""

from dataclasses import dataclass

from ..wire import digest, fields, key, need


@dataclass(frozen=True)
class Fragment:
    rail: str
    run: str
    fragment: str
    rows: list

    @classmethod
    def parse(cls, payload):
        fields(payload, ('rail', 'run', 'fragment', 'rows'))
        rail, run, fragment = (key(payload[label], label) for label in ('rail', 'run', 'fragment'))
        rows = payload['rows']
        need(isinstance(rows, list) and 1 <= len(rows) <= 256, 'supply 1..256 readings')
        return cls(rail, run, fragment, rows)

    def normalized(self, rail):
        rows = {}
        for row in self.rows:
            fields(row, ('reading', 'tag', 'x'), ('y',))
            label = key(row['reading'], 'reading')
            need(label not in rows, 'duplicate reading in fragment')
            tag = row['tag']
            need(tag in ('sight', 'blank'), 'tag must be sight or blank')
            x = rail.input.inspect(row['x'], 'x')
            if tag == 'blank':
                need('y' not in row, 'blank reading has an output value')
                y = None
            else:
                need('y' in row, 'sight reading is missing y')
                y = str(rail.output.inspect(row['y'], 'y'))
            rows[label] = {'reading': label, 'x': str(x), 'tag': tag, 'y': y}
        return [rows[label] for label in sorted(rows)]


def header(rail, run, meter, rows):
    contents = [[row['reading'], row['tag'], row['x'], row['y']] for row in rows]
    return digest([rail, run, meter, contents])


def tally(rows):
    sight, blank = 0, 0
    for row in rows:
        if row['tag'] == 'sight':
            sight += 1
        else:
            blank += 1
    return {'sight': sight, 'blank': blank, 'measured_ticks': len({row['x'] for row in rows if row['tag'] == 'sight'})}
