"""Register UI regression checks."""

from __future__ import annotations

import inspect

from src.ui import register


def test_register_detail_widget_keys_are_scoped_by_document_id():
    source = inspect.getsource(register._render_detail_panel)

    assert 'detail_key = f"det_{doc.document_id}"' in source
    assert 'key=f"{detail_key}_title"' in source
    assert 'key=f"{detail_key}_family"' in source
    assert 'key=f"{detail_key}_status"' in source
    assert 'key=f"{detail_key}_supersede_target"' in source

    assert 'key="det_title"' not in source
    assert 'key="det_family"' not in source
    assert 'key="det_status"' not in source
    assert 'key="det_supersede_target"' not in source
