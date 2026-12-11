"""Persistence for batch calibration outcomes keyed by the sealed run."""

from ..wire import canonical, digest, need


def save_record(db, rail, run, seal, fit, evidence):
    """Insert the deterministic calibration record or verify a repeat call."""
    if fit.ruler is not None:
        material = fit.ruler.wire()
    else:
        material = {'status': fit.status, 'evidence': evidence}
    proof = digest(material)
    coefficients = canonical(list(fit.coefficients)) if fit.coefficients is not None else None
    evidence_text = canonical(evidence)
    row = db.execute(
        'SELECT seal,status,reason,evidence,coefficients,proof FROM calibrations '
        'WHERE rail=? AND run=?', (rail, run)).fetchone()
    if row is None:
        db.execute(
            'INSERT INTO calibrations (rail,run,seal,status,reason,evidence,coefficients,proof) '
            'VALUES (?,?,?,?,?,?,?,?)',
            (rail, run, seal, fit.status, fit.reason, evidence_text, coefficients, proof))
        return True, proof
    matches = (row['seal'] == seal and row['status'] == fit.status and row['proof'] == proof
               and row['evidence'] == evidence_text and row['coefficients'] == coefficients)
    need(matches, 'stored calibration disagrees with recomputation from sealed evidence', 500)
    return False, proof


def load_record(db, rail, run):
    row = db.execute('SELECT * FROM calibrations WHERE rail=? AND run=?', (rail, run)).fetchone()
    need(row is not None, 'no batch calibration has been recorded for this sealed run', 404)
    return row
