"""前端 3D 模拟器机型配置一致性守卫。

防止出现"选择按钮存在但 MODEL_SPECS 缺失机型"（或反之）的回归，
并校验 README 中机型参数表与代码一致。
"""
import re
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent
SIM_3D = PROJECT_DIR / "frontend" / "student" / "simulator3d.html"
README = PROJECT_DIR / "README.md"

# 与 README 机型表一致的期望值
EXPECTED_OCTO = {
    "armCount": 8,
    "armLen": 0.50,
    "scale": 1.30,
    "cargoKg": 10,
    "accel": 4.2,
    "maxHspd": 3.6,
    "maxVspd": 2.2,
    "dragH": 1.5,
    "dragV": 1.4,
    "batteryRate": 85,
}


def _sim_html() -> str:
    assert SIM_3D.exists(), f"缺少 3D 模拟器页面: {SIM_3D}"
    return SIM_3D.read_text(encoding="utf-8")


def _model_specs_block(html: str) -> str:
    m = re.search(r"const MODEL_SPECS = \{(.*?)\n\};", html, re.S)
    assert m, "MODEL_SPECS 配置块缺失"
    return m.group(1)


def test_model_specs_contains_all_three_models():
    block = _model_specs_block(_sim_html())
    for model in ("quad:", "hexa:", "octo:"):
        assert model in block, f"MODEL_SPECS 缺少 {model.rstrip(':')}"


def test_octo_spec_values_match_readme():
    block = _model_specs_block(_sim_html())
    octo = re.search(r"octo: \{(.*?)\},", block, re.S).group(1)
    for key, value in EXPECTED_OCTO.items():
        found = re.search(rf"{key}:\s*([\d.]+)", octo)
        assert found, f"octo 配置缺少字段 {key}"
        assert float(found.group(1)) == value, \
            f"octo.{key}={found.group(1)} 与期望 {value} 不符（README 是否同步更新？）"


def test_pick_buttons_cover_all_models():
    html = _sim_html()
    for model in ("quad", "hexa", "octo"):
        assert f'data-model="{model}"' in html, f"选择按钮缺少 {model}"
        assert f"pickModel('{model}')" in html, f"按钮未绑定 pickModel('{model}')"


def test_readme_documents_octo():
    readme = README.read_text(encoding="utf-8")
    assert "八旋翼重载机" in readme, "README 机型表未包含八旋翼"
    assert re.search(r"\|\s*八旋翼重载机\s*\|", readme), "README 机型表格式异常"


def test_backend_battery_rates_match_frontend():
    """防作弊电量校验系数必须与前端 MODEL_SPECS.batteryRate 一致。"""
    import sys
    sys.path.insert(0, str(BACKEND_DIR))
    from app.services.anti_cheat import DRONE_BATTERY_RATE

    block = _model_specs_block(_sim_html())
    for model, rate in DRONE_BATTERY_RATE.items():
        m = re.search(rf"{model}: \{{(.*?)\}},", block, re.S)
        assert m, f"MODEL_SPECS 缺少 {model}"
        found = re.search(r"batteryRate:\s*([\d.]+)", m.group(1))
        assert found, f"{model} 配置缺少 batteryRate"
        assert float(found.group(1)) == rate, (
            f"{model} 前端 batteryRate={found.group(1)} 与后端 {rate} 不一致"
        )
