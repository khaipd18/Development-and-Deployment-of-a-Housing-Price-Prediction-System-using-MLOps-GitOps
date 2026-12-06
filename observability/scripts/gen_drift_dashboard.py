"""Sinh ConfigMap dashboard Grafana cho Data Drift (T11).

Chạy:  python3 gen_drift_dashboard.py > observability/grafana-dashboard-housing-drift.yaml

Mọi metric dùng ở đây đều do API phát ra qua DriftCollector, tên đã chốt với Ân.
Giá trị là TOÀN CỤC (mọi pod đọc cùng một file drift/latest.json trên S3), nên dùng
max() để gộp các replica lại thành một chuỗi thay vì vẽ chồng nhiều đường giống nhau.
"""
import json

DS = {"type": "prometheus", "uid": "${DS_PROMETHEUS}"}


def target(expr, legend=None, instant=False):
    t = {"datasource": DS, "expr": expr, "refId": "A"}
    if legend:
        t["legendFormat"] = legend
    if instant:
        t["instant"] = True
    return t


def stat(title, expr, gx, gy, gw, gh, unit=None, mappings=None, steps=None, text_size=36):
    fc = {"unit": unit} if unit else {}
    if mappings:
        fc["mappings"] = mappings
    if steps:
        fc["thresholds"] = {"mode": "absolute", "steps": steps}
    else:
        fc["thresholds"] = {"mode": "absolute", "steps": [{"color": "text", "value": None}]}
    return {
        "type": "stat", "title": title, "datasource": DS,
        "gridPos": {"x": gx, "y": gy, "w": gw, "h": gh},
        "fieldConfig": {"defaults": fc, "overrides": []},
        "options": {
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "colorMode": "background", "graphMode": "none",
            "textMode": "auto", "text": {"valueSize": text_size},
        },
        "targets": [target(expr, instant=True)],
    }


# Quy tắc drift (schema 2, PR #92 repo chính): drift khi PSI decile của GIÁ THẬT hoặc
# của GIÁ DỰ ĐOÁN (model đang serve) >= 0,10. PSI từng feature chỉ để chẩn đoán.
# Dải vàng 0,07 là dải theo dõi Ân chốt, không kích hoạt CT.
WATCH, GATE, FEATURE_PSI = 0.07, 0.10, 0.20

GATE_STEPS = [{"color": "green", "value": None},
              {"color": "yellow", "value": WATCH},
              {"color": "red", "value": GATE}]

panels = [
    stat(
        "Drift status", "max(housing_drift_detected)", 0, 0, 5, 5,
        mappings=[{"type": "value", "options": {
            "0": {"text": "No drift", "color": "green", "index": 0},
            "1": {"text": "DRIFT", "color": "red", "index": 1}}}],
        steps=[{"color": "green", "value": None}, {"color": "red", "value": 1}],
    ),
    stat(
        "Last check",
        "time() - max(housing_drift_last_detection_timestamp_seconds)",
        5, 0, 5, 5, unit="s",
        steps=[{"color": "green", "value": None},
               {"color": "yellow", "value": 2592000},   # 30 ngày
               {"color": "red", "value": 3888000}],     # 45 ngày
        text_size=28,
    ),
    stat("PSI — actual price", "max(housing_target_drift_psi)", 10, 0, 5, 5, steps=GATE_STEPS),
    stat("PSI — predicted price", "max(housing_prediction_drift_psi)", 15, 0, 5, 5, steps=GATE_STEPS),
    stat(
        "Features over 0.2 (diagnostic)",
        "max(housing_drift_features_drifted)", 20, 0, 4, 5, text_size=28,
        steps=[{"color": "green", "value": None}, {"color": "orange", "value": 1}],
    ),
    {
        "type": "timeseries",
        "title": "Drift decision — PSI of actual vs predicted price (CT trigger 0.10)",
        "description": ("Drift when the decile PSI of the actual price OR of the price "
                        "predicted by the serving model reaches 0.10, comparing new listings "
                        "with the model's training rows. Yellow 0.07 is a watch band only. "
                        "With decile bins, 0.10 corresponds to a uniform price shift of "
                        "roughly +20% / -15%."),
        "datasource": DS, "gridPos": {"x": 0, "y": 5, "w": 14, "h": 9},
        "fieldConfig": {"defaults": {
            "custom": {"drawStyle": "line", "lineWidth": 2, "fillOpacity": 10,
                       "showPoints": "auto", "spanNulls": True,
                       "thresholdsStyle": {"mode": "line+area"}},
            "min": 0, "decimals": 3,
            "thresholds": {"mode": "absolute", "steps": GATE_STEPS},
        }, "overrides": []},
        "options": {"legend": {"displayMode": "list", "placement": "bottom"},
                    "tooltip": {"mode": "multi"}},
        "targets": [
            target("max(housing_target_drift_psi)", "Actual price"),
            dict(target("max(housing_prediction_drift_psi)", "Predicted price"), refId="B"),
        ],
    },
    {
        "type": "bargauge",
        "title": "PSI per feature (diagnostic only, not a CT trigger)",
        "description": ("Explains which inputs moved when the decision PSI rises. "
                        "Categorical features keep their top 20 categories."),
        "datasource": DS, "gridPos": {"x": 14, "y": 5, "w": 10, "h": 9},
        "fieldConfig": {"defaults": {
            "min": 0, "decimals": 3,
            "thresholds": {"mode": "absolute", "steps": [
                {"color": "green", "value": None},
                {"color": "yellow", "value": 0.1},
                {"color": "orange", "value": FEATURE_PSI}]},
        }, "overrides": []},
        "options": {"displayMode": "gradient", "orientation": "horizontal",
                    "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                    "showUnfilled": True},
        "targets": [target("max by (feature) (housing_drift_feature_psi)", "{{feature}}")],
    },
]

dashboard = {
    "uid": "housing-mlops-drift",
    "title": "Housing MLOps — Data Drift",
    "tags": ["housing", "mlops", "T11", "drift"],
    "timezone": "browser",
    "schemaVersion": 39,
    "version": 2,
    "refresh": "1m",
    "time": {"from": "now-7d", "to": "now"},
    "templating": {"list": [{
        "name": "DS_PROMETHEUS", "type": "datasource", "query": "prometheus",
        "current": {}, "hide": 0, "label": "Data source",
    }]},
    "panels": panels,
}

body = json.dumps(dashboard, ensure_ascii=False, indent=2)
indented = "\n".join("      " + line for line in body.splitlines())

print(f"""# Dashboard Grafana cho Data Drift (T11). Sidecar của kube-prometheus-stack tự nạp
# mọi ConfigMap mang nhãn grafana_dashboard="1".
#
# Metric do DriftCollector trong API phát ra; nó chỉ ĐỌC drift/latest.json trên S3 chứ
# không tự tính drift. Mọi pod đọc cùng một file nên giá trị là toàn cục — dùng max()
# để gộp replica thay vì vẽ chồng nhiều đường giống hệt nhau.
#
# Tách khỏi dashboard API vì hai thứ trả lời hai câu khác nhau: dashboard kia hỏi
# "dịch vụ có khoẻ không", dashboard này hỏi "dữ liệu còn giống lúc train không".
apiVersion: v1
kind: ConfigMap
metadata:
  name: grafana-dashboard-housing-drift
  namespace: observability
  labels:
    grafana_dashboard: "1"
data:
  housing-drift.json: |
{indented}""")
