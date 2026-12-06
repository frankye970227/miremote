import copy
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

import pytest
from miremote_windows.config import default_config,validate,validate_action,stroke,action,load
from miremote_windows.presets import catalog,source_catalog,apply,upgrade,get,changes
from miremote_windows.engine import MappingEngine


def test_export_matches_current_swift_source():
    from tools.export_mac_presets import extract
    assert extract()==source_catalog()


def test_all_source_ids_and_categories_are_present():
    assert len(catalog())==17
    assert {p["id"] for p in catalog()}=={p["id"] for p in source_catalog()["presets"]}
    assert {c:sum(p["category"]==c for p in catalog()) for c in ("work","layers","media","meetings")}=={"work":7,"layers":3,"media":4,"meetings":3}


def test_every_binding_slot_is_preserved_and_windows_actions_validate():
    for p,source in zip(catalog(),source_catalog()["presets"]):
        assert p["id"]==source["id"]
        assert p["bindings"].keys()==source["bindings"].keys()
        for key,b in p["bindings"].items():
            assert b.keys()==source["bindings"][key].keys()
            for slot,a in b.items():
                if slot in {"gesture","layers"}:
                    assert a.keys()==source["bindings"][key][slot].keys()
                    for child in a.values():
                        validate_action(child)
                else:
                    validate_action(a)
        assert "left_cmd" not in json.dumps(p["bindings"])
        assert "left_option" not in json.dumps(p["bindings"])


def test_fill_protects_existing_and_force_overrides_only_preset_slots():
    c=default_config()
    c["profiles"]["demo.exe"]={"tv":{"tap":action("none"),"hold":stroke("x")},"ok":{"tap":stroke("y")}}
    original=copy.deepcopy(c)
    filled=apply(c,"meeting_zoom","DEMO.EXE")
    assert filled["profiles"]["demo.exe"]["tv"]=={"tap":action("none"),"hold":stroke("x"),"double":stroke("v","alt")}
    forced=apply(c,"meeting_zoom","DEMO.EXE",force=True)
    assert forced["profiles"]["demo.exe"]["tv"]["tap"]==stroke("a","alt")
    assert forced["profiles"]["demo.exe"]["tv"]["hold"]==stroke("x")
    assert forced["profiles"]["demo.exe"]["ok"]==c["profiles"]["demo.exe"]["ok"]
    assert c==original


def test_nested_slot_merge_preserves_custom_modes():
    c=default_config()
    c["profiles"]["demo.exe"]={"menu":{"layers":{"1":stroke("z"),"2":action("none")}}}
    filled=apply(c,"browser_chrome","demo.exe")
    assert filled["profiles"]["demo.exe"]["menu"]["layers"]=={"1":stroke("z"),"2":action("none")}
    forced=apply(c,"browser_chrome","demo.exe",force=True)
    assert forced["profiles"]["demo.exe"]["menu"]["layers"]["1"]==stroke("z")
    assert forced["profiles"]["demo.exe"]["menu"]["layers"]["2"]==stroke("k","ctrl")


def test_mac_only_templates_require_explicit_windows_target():
    c=default_config()
    for p in catalog():
        if p["macOnly"]:
            with pytest.raises(ValueError):
                apply(c,p["id"])
            validate(apply(c,p["id"],"demo.exe"))


def test_no_mac_bundle_ids_are_written_as_windows_profiles():
    c=default_config()
    assert all(p=="global" or p.lower().endswith(".exe") for p in c["profiles"])
    with pytest.raises(ValueError):
        apply(c,"browser_chrome","com.google.Chrome")
    with pytest.raises(ValueError):
        apply(c,"browser_chrome","global")


def test_upgrade_is_one_time_and_keeps_custom_bindings():
    c=default_config()
    c.pop("presetCatalogVersion")
    c["profiles"]={"global":{"ok":{"tap":stroke("return")}},"Codex.exe":{"ok":{"hold":stroke("x")}}}
    upgraded=upgrade(c)
    assert upgraded["profiles"]["Codex.exe"]["ok"]["hold"]==stroke("x")
    assert "Zoom.exe" in upgraded["profiles"]
    del upgraded["profiles"]["Zoom.exe"]
    assert "Zoom.exe" not in upgrade(upgraded)["profiles"]


def test_load_upgrade_does_not_write_original_file():
    c=default_config()
    c.pop("presetCatalogVersion")
    c["profiles"].pop("Claude.exe")
    with tempfile.TemporaryDirectory() as temp:
        path=Path(temp)/"config.json"
        contents=json.dumps(c)
        path.write_text(contents,encoding="utf-8")
        assert "Claude.exe" in load(path)["profiles"]
        assert path.read_text(encoding="utf-8")==contents


def test_zoom_feishu_and_keynote_have_explicit_windows_corrections():
    assert get("meeting_zoom")["bindings"]["tv"]["tap"]==stroke("a","alt")
    assert get("chat_feishu")["bindings"]["menu"]["layers"]["2"]==stroke("d","ctrl","shift")
    assert get("present_keynote")["bindings"]["ok"]["tap"]==stroke("f5")


def test_app_navigation_mode_survives_foreground_app_switch():
    e=MappingEngine(default_config(),lambda a:None)
    e.locked=3
    e.set_profile("chrome.exe")
    assert e.layer==3
    assert e.tap_action(e.effective_binding("left"),"left")["type"]=="macro"


def test_preview_is_read_only_and_marks_conflicts():
    c=default_config()
    old=copy.deepcopy(c)
    c["profiles"]["demo.exe"]={"tv":{"tap":stroke("x")}}
    before=copy.deepcopy(c)
    rows=changes(c,"meeting_zoom","demo.exe")
    assert rows[0][-1] is True
    assert c==before
