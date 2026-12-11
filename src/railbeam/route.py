"""One transaction boundary for terminal commands and HTTP requests."""

from .calibration import service as calibration
from .cards import service as cards
from .captures import service as captures
from .head import service as head
from .journal import service as journal
from .rails import service as rails
from .scales import service as scales
from .shutters import service as shutters
from .wire import need


VIEWS = {
    'rail': rails.describe_rail,
    'rails': rails.list_rails,
    'axes': rails.inspect_axes,
    'grid': rails.reference_grid,
    'bench-status': rails.bench_status,
    'bench-rails': rails.bench_rails,
    'normalize': rails.normalize,
    'denormalize': rails.denormalize,
    'readings': captures.list_readings,
    'fragment': captures.inspect_fragment,
    'fragments': captures.list_fragments,
    'verify-run': captures.verify_run,
    'calibration': calibration.calibration_query,
    'scale': scales.inspect_scale,
    'profiles': scales.list_profiles,
    'positions': scales.check_positions,
    'compare-profiles': scales.side_by_side,
    'diagnose': scales.lesson,
    'shade': shutters.show,
    'passable': shutters.check_position,
    'shade-history': shutters.history,
    'compare-shade': shutters.compare_shade,
    'clearance': shutters.check_window,
    'verify-shade': shutters.verify_history,
    'card': cards.view_card,
    'bay': cards.state,
    'monitor': cards.read_monitor,
    'preview': head.preview,
    'pulse-receipt': head.receipt,
    'pulses': head.list_receipts,
    'head-status': head.activity,
    'output-meter': head.inspect_output_meter,
    'check-marks': head.check_marks,
    'journal': journal.timeline,
    'journal-state': journal.state,
    'audit-job': journal.audit_job,
    'audit-pulse': journal.audit_pulse,
    'rollup': journal.rollup,
    'job-events': journal.job_events,
    'pulse-links': journal.probe_links,
}
WRITES = {
    'register': rails.register_rail,
    'open-capture': captures.create_run,
    'capture': captures.record,
    'seal': captures.seal_run,
    'calibrate': calibration.calibrate,
    'batch-calibrate': calibration.calibrate,
    'batch-calibration': calibration.calibrate,
    'set-scale': scales.make_scale,
    'set-shade': shutters.update,
    'prepare': cards.prepare,
    'fit': cards.load_card,
    'eject': cards.eject_card,
    'mount-monitor': cards.install_monitor,
    'release-monitor': cards.release_monitor,
    'emit': head.emit,
}


def execute(store, action, packet):
    writing = action in WRITES
    function = (WRITES if writing else VIEWS).get(action)
    need(function is not None, 'unknown rail operation', 404)
    with store.session(writing) as db:
        return function(db, packet)
