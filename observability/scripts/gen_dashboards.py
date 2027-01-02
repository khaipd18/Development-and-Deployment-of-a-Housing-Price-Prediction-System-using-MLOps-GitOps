"""Sinh ba dashboard Grafana (API, Data Drift, So sánh mô hình), mỗi cái hai ngôn ngữ EN/VI.

Chạy từ gốc repo:  python3 observability/scripts/gen_dashboards.py
Ghi đè observability/grafana-dashboard-housing-{api,drift,compare}.yaml. ĐỪNG sửa tay các file đó:
CI sinh lại và báo lỗi nếu khác.

Grafana không có nút đổi ngôn ngữ cho nội dung dashboard (tiêu đề, mô tả là chữ cố
định trong JSON). Vì vậy mỗi dashboard có hai bản cùng cấu trúc, cùng query, chỉ khác
chữ; góc trên có link nhảy sang bản kia, giữ nguyên khoảng thời gian và biến. Hai bản
nằm chung một ConfigMap (hai khoá), sidecar nạp mỗi khoá thành một dashboard.

Chi phí: dashboard chỉ là JSON, query chỉ chạy khi có người mở; hai bản dùng cùng
metric nên Prometheus không lưu thêm gì.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DS = {"type": "prometheus", "uid": "${DS_PROMETHEUS}"}
LANGS = ("en", "vi")
OTHER = {"en": "vi", "vi": "en"}

# Quy tắc drift (schema 2, PR #92 repo chính): drift khi PSI decile của GIÁ THẬT hoặc
# của GIÁ DỰ ĐOÁN (model đang serve) >= 0,10. PSI từng feature chỉ để chẩn đoán.
# Dải vàng 0,07 là dải theo dõi Ân chốt, không kích hoạt CT.
WATCH, GATE, FEATURE_PSI = 0.07, 0.10, 0.20

TEXT = {
    "en": {
        "switch": "Tiếng Việt",
        "no_data": "No data",
        "switch_tip": "Xem bản tiếng Việt của dashboard này",
        "data_source": "Data source",
        "environment": "Environment",
        # API
        "api.title": "Housing MLOps — API & Resources",
        "api.latency": "/predict latency — p50 / p95 / p99",
        "api.latency_desc": ("Latency percentiles of the prediction endpoint itself. The histogram has "
                             "no status label, so failed requests are included."),
        "api.rate": "Request rate by endpoint",
        "api.rate_desc": "Traffic per endpoint, to see where load comes from when latency rises.",
        "api.errors": "5xx error ratio",
        "api.errors_desc": ("Reuses the recording rule housing:api_error_ratio5m, the same definition "
                            "the alert and the canary analysis use."),
        "api.status": "Responses by status code",
        "api.status_desc": ("Full status codes (should_group_status_codes=False), so 503 (model missing) "
                            "is separated from 422 (invalid input)."),
        "api.cpu": "CPU by pod",
        "api.cpu_desc": "From cAdvisor. Rising latency with CPU at its limit is the signal for the HPA to scale out.",
        "api.mem": "Memory by pod",
        "api.mem_desc": ("Working set. The XGBoost model is loaded in-process, so the API uses more "
                         "memory than the web pod."),
        # Drift
        "drift.title": "Housing MLOps — Data Drift",
        "drift.status": "Drift status",
        "drift.no": "No drift",
        "drift.yes": "DRIFT",
        "drift.last": "Last check",
        "drift.actual": "PSI — actual price",
        "drift.predicted": "PSI — predicted price",
        "drift.decision": "PSI of actual and predicted price (drift at ≥ 0.10)",
        "drift.decision_desc": ("Drift (which triggers retraining, CT) when the decile PSI of the actual price OR of the price predicted by "
                                "the serving model reaches 0.10, comparing new listings with the model's "
                                "training rows. Yellow 0.07 is a watch band only. With decile bins, 0.10 "
                                "corresponds to a uniform price shift of roughly +20% / -15%."),
        "drift.legend_actual": "Actual price",
        "drift.legend_predicted": "Predicted price",
        "drift.shift_actual": "Actual price",
        "drift.shift_predicted": "Predicted price",
        "drift.then": "Training", "drift.now": "New", "unit.bn": "bn",
        "drift.shift_desc": ("Sort the listings by price and take the one in the middle (the median): its price in the listings the "
                             "model was trained on, in the new listings, and whether it went Up or Down. Up = new "
                             "listings are pricier, Down = cheaper. Green within 10%; yellow from 10% up to the move "
                             "that matches the PSI trigger (up 20% / down 15%); red beyond it. PSI has no direction, "
                             "this tile adds it. It does not decide drift."),
        "drift.up": "Up",
        "drift.down": "Down",
        "drift.flat": "No change",
        "drift.howto_title": "How to read this",
        "drift.howto": ("**PSI** measures how different the prices of new listings are from the prices the model "
                        "was trained on.\n\n"
                        "- Below **0.07**: fine\n"
                        "- **0.07–0.10**: keep an eye on it\n"
                        "- **0.10** or more (actual *or* predicted price): **drift** → retrain the model\n\n"
                        "A PSI of 0.10 corresponds to prices moving evenly by about **+20% / −15%**. "
                        "The two tiles on the right: price of the **middle listing** at training → new, with **Up/Down**."),
        "drift.cutoff": "Cutoff date",
        "drift.cutoff_desc": ("Listings posted before this day are the ones the serving model was trained on; listings "
                              "from this day on are the new listings compared with them."),
        "drift.ref_window": "Training listings (before cutoff)",
        "drift.cur_window": "New listings (from cutoff)",
        "drift.window_desc": "Posting dates and number of listings in each group that the drift check compares.",
        "drift.from": "From", "drift.to": "To", "drift.count": "Listings",
        "dist.phuong_group": "Ward: top 5 wards by listings",
        "dist.du_an_group": "Project: top 5 projects by listings",
        "dist.chu_dau_tu": "Developer: top 5 developers by listings",
        "dist.phap_ly": "Legal status: listings by type",
        "dist.desc": ("Each group has two bars: what % of the training listings (before the cutoff) and what % of the "
                      "new listings belong to it. Bars of similar length mean the mix did not change. Groups are the "
                      "5 largest at training time; 'All others' is everything else. 'Khác' means the group could not "
                      "be identified or was too small and merged during data cleaning. Diagnostic only."),
        "dist.rest": "All others",
        "dist.train": "% of training listings",
        "dist.new": "% of new listings",
        "drift.num_title": "Numeric features: middle value",
        "drift.num_desc": ("Middle value (median) of each numeric feature in the listings the model was trained on vs in new listings. "
                           "Trend says whether it went up or down; Change is by how many percent. Diagnostic only, it "
                           "does not decide drift. Latitude/longitude are left out."),
        "col.feature": "Feature", "col.group": "Group", "col.train": "Training", "col.new": "New",
        "col.share_train": "% at training", "col.share_new": "% new", "col.trend": "Trend",
        "col.change_pct": "Change",
        "drift.per_feature": "PSI per feature (diagnostic)",
        "drift.per_feature_desc": ("Diagnostic only, it does not trigger retraining. Explains which inputs moved when the decision PSI rises. Categorical "
                                   "features keep their top 20 categories."),
    },
    "vi": {
        "switch": "English",
        "no_data": "Chưa có dữ liệu",
        "switch_tip": "View the English version of this dashboard",
        "data_source": "Nguồn dữ liệu",
        "environment": "Môi trường",
        "api.title": "Housing MLOps — API và tài nguyên",
        "api.latency": "Độ trễ /predict — p50 / p95 / p99",
        "api.latency_desc": ("Phân vị độ trễ của chính endpoint dự đoán. Histogram không có nhãn status "
                             "nên số này gộp cả request lỗi."),
        "api.rate": "Số request theo endpoint",
        "api.rate_desc": "Lưu lượng từng endpoint, để biết tải đến từ đâu khi độ trễ tăng.",
        "api.errors": "Tỷ lệ lỗi 5xx",
        "api.errors_desc": ("Dùng lại recording rule housing:api_error_ratio5m, cùng định nghĩa với alert "
                            "và với phân tích canary."),
        "api.status": "Phân bố mã trạng thái",
        "api.status_desc": ("Mã đầy đủ nhờ should_group_status_codes=False, nên tách được 503 (thiếu model) "
                            "với 422 (sai đầu vào)."),
        "api.cpu": "CPU theo pod",
        "api.cpu_desc": "Từ cAdvisor. Độ trễ tăng mà CPU chạm trần là dấu hiệu để HPA tăng số pod.",
        "api.mem": "Bộ nhớ theo pod",
        "api.mem_desc": "Working set. Model XGBoost nạp trong tiến trình nên API tốn bộ nhớ hơn pod web.",
        "drift.title": "Housing MLOps — Drift dữ liệu",
        "drift.status": "Trạng thái drift",
        "drift.no": "Không drift",
        "drift.yes": "CÓ DRIFT",
        "drift.last": "Lần đo gần nhất",
        "drift.actual": "PSI — giá thật",
        "drift.predicted": "PSI — giá dự đoán",
        "drift.decision": "PSI giá thật và giá dự đoán (drift khi ≥ 0,10)",
        "drift.decision_desc": ("Drift (kích hoạt train lại, CT) khi PSI decile của giá thật HOẶC của giá do model đang serve dự đoán "
                                "đạt 0,10, so tin mới với các dòng model đã học. Dải vàng 0,07 chỉ để theo "
                                "dõi. Với bin decile, 0,10 tương ứng giá dịch đều khoảng +20% / -15%."),
        "drift.legend_actual": "Giá thật",
        "drift.legend_predicted": "Giá dự đoán",
        "drift.shift_actual": "Giá thật",
        "drift.shift_predicted": "Giá dự đoán",
        "drift.then": "Lúc train", "drift.now": "Tin mới", "unit.bn": "tỷ",
        "drift.shift_desc": ("Xếp các tin theo giá, lấy căn đứng giữa (trung vị): giá của căn đó trong các tin model đã học, trong "
                             "tin mới, và tăng hay giảm. Tăng = tin mới đắt hơn, Giảm = rẻ hơn. Xanh: lệch dưới 10%; "
                             "vàng: từ 10% tới mức tương đương ngưỡng PSI (tăng 20% / giảm 15%); đỏ: vượt mức đó. PSI "
                             "không có chiều, ô này cho biết chiều. Không dùng để quyết định drift."),
        "drift.up": "Tăng",
        "drift.down": "Giảm",
        "drift.flat": "Không đổi",
        "drift.howto_title": "Cách đọc",
        "drift.howto": ("**PSI** đo giá của tin mới khác bao nhiêu so với giá lúc model được train.\n\n"
                        "- Dưới **0,07**: ổn\n"
                        "- **0,07–0,10**: cần theo dõi\n"
                        "- Từ **0,10** (giá thật *hoặc* giá dự đoán): **drift** → train lại model\n\n"
                        "PSI 0,10 tương đương giá dịch đều khoảng **+20% / −15%**. "
                        "Hai ô bên phải: giá **căn đứng giữa** lúc train → tin mới, kèm **Tăng/Giảm**."),
        "drift.cutoff": "Ngày cắt",
        "drift.cutoff_desc": ("Tin đăng trước ngày này là các tin model đang chạy đã học; tin đăng từ ngày này trở đi "
                              "là tin mới, được đem so với chúng."),
        "drift.ref_window": "Tin lúc train (trước ngày cắt)",
        "drift.cur_window": "Tin mới (từ ngày cắt)",
        "drift.window_desc": "Khoảng ngày đăng và số tin của từng nhóm mà phép đo drift đem so với nhau.",
        "drift.from": "Từ ngày", "drift.to": "Đến ngày", "drift.count": "Số tin",
        "dist.phuong_group": "Phường: 5 phường nhiều tin nhất",
        "dist.du_an_group": "Dự án: 5 dự án nhiều tin nhất",
        "dist.chu_dau_tu": "Chủ đầu tư: 5 chủ đầu tư nhiều tin nhất",
        "dist.phap_ly": "Pháp lý: tin theo loại giấy tờ",
        "dist.desc": ("Mỗi nhóm có hai cột: bao nhiêu % số tin lúc train (trước ngày cắt) và bao nhiêu % số tin mới "
                      "thuộc nhóm đó. Hai cột dài gần bằng nhau nghĩa là tỷ lệ không đổi. Các nhóm là 5 nhóm nhiều "
                      "tin nhất lúc train; 'Các nhóm còn lại' gộp phần còn lại. 'Khác' là tin không xác định được "
                      "nhóm, hoặc thuộc nhóm quá nhỏ đã gộp khi làm sạch dữ liệu. Chỉ để chẩn đoán."),
        "dist.rest": "Các nhóm còn lại",
        "dist.train": "% tin lúc train",
        "dist.new": "% tin mới",
        "drift.num_title": "Đặc điểm số: giá trị giữa",
        "drift.num_desc": ("Giá trị ở giữa (trung vị) của từng đặc điểm số trong các tin model đã học và trong tin mới. "
                           "Xu hướng cho biết tăng hay giảm; Thay đổi là tăng/giảm bao nhiêu phần trăm. Chỉ để chẩn "
                           "đoán, không quyết định drift. Vĩ độ/kinh độ không đưa vào."),
        "col.feature": "Đặc điểm", "col.group": "Nhóm", "col.train": "Lúc train", "col.new": "Tin mới",
        "col.share_train": "% tin lúc train", "col.share_new": "% tin mới", "col.trend": "Xu hướng",
        "col.change_pct": "Thay đổi",
        "drift.per_feature": "PSI theo từng feature (chẩn đoán)",
        "drift.per_feature_desc": ("Chỉ để chẩn đoán, không kích hoạt train lại. Cho biết đầu vào nào dịch chuyển khi PSI quyết định tăng. Feature dạng "
                                   "nhóm giữ 20 nhóm lớn nhất."),
    },
}

UID = {"api": "housing-mlops-api", "drift": "housing-mlops-drift"}

# Tên feature trong metric là tên cột trong code (phuong_group, so_phong_ngu...). Biểu đồ PSI
# theo feature hiện tên dễ đọc qua override theo tên chuỗi, khớp nhãn trên web.
FEATURE_NAMES = {
    "en": {"dien_tich_m2": "Floor area", "so_phong_ngu": "Bedrooms", "so_toilet": "Bathrooms",
           "lat": "Latitude", "lng": "Longitude", "phuong_group": "Ward", "chu_dau_tu": "Developer",
           "phap_ly": "Legal status", "du_an_group": "Project"},
    "vi": {"dien_tich_m2": "Diện tích", "so_phong_ngu": "Số phòng ngủ", "so_toilet": "Số toilet",
           "lat": "Vĩ độ", "lng": "Kinh độ", "phuong_group": "Phường", "chu_dau_tu": "Chủ đầu tư",
           "phap_ly": "Pháp lý", "du_an_group": "Dự án"},
}


# Tên đặc điểm có đơn vị, dùng trong bảng lệch theo đơn vị.
FEATURE_UNIT_NAMES = {
    "en": {"dien_tich_m2": "Floor area (m²)", "so_phong_ngu": "Bedrooms", "so_toilet": "Bathrooms"},
    "vi": {"dien_tich_m2": "Diện tích (m²)", "so_phong_ngu": "Số phòng ngủ", "so_toilet": "Số toilet"},
}


def _instant_table(expr: str, ref: str) -> dict:
    return {"datasource": DS, "expr": expr, "refId": ref, "instant": True, "format": "table"}


def _name_mapping(names: dict) -> dict:
    return {"type": "value", "options": {code: {"text": name, "index": i} for i, (code, name) in enumerate(names.items())}}


SHIFT_CELL = {"id": "custom.cellOptions", "value": {"type": "color-text"}}


def shift_table(lang: str, *, numeric: bool, x: int, y: int, w: int, h: int) -> dict:
    """Bảng lệch theo đơn vị: lúc train, tin mới, xu hướng (Tăng/Giảm/Không đổi) [, mức thay đổi].

    Ba truy vấn tức thời nối theo cột feature (joinByField). Chỉ A giữ nhãn `category`, nếu không
    bảng lặp cột nhóm. C gắn nhãn `huong` bằng label_replace và trả trị tuyệt đối của thay đổi,
    giống hai ô "thay đổi" phía trên. Bảng nhóm không hiện số điểm % (dễ nhầm với %): nhìn
    "8% → 9%" kèm "Tăng" là đủ.
    """
    t = TEXT[lang]
    summary = "median" if numeric else "top_share"
    keep = 'feature!~"lat|lng"' if numeric else ""
    sel = ",".join(filter(None, [f'summary="{summary}"', keep]))
    by_a = "feature" if numeric else "feature, category"
    shift = f"max by (feature) (housing_drift_feature_shift{{{sel}}})"
    flat = 0.005   # dưới 0,5% (số) hoặc 0,5 điểm % (nhóm) coi là không đổi
    trend = (f'label_replace({shift} > {flat}, "huong", "{t["drift.up"]}", "", "")'
             f' or label_replace(-({shift}) > {flat}, "huong", "{t["drift.down"]}", "", "")'
             f' or label_replace(abs({shift}) <= {flat}, "huong", "{t["drift.flat"]}", "", "")')
    targets = [
        _instant_table(f'max by ({by_a}) (housing_drift_feature_value{{{sel},window="reference"}})', "A"),
        _instant_table(f'max by (feature) (housing_drift_feature_value{{{sel},window="current"}})', "B"),
        _instant_table(trend, "C"),
    ]
    names = FEATURE_UNIT_NAMES[lang] if numeric else {k: v for k, v in FEATURE_NAMES[lang].items()
                                                      if k in ("phuong_group", "du_an_group", "chu_dau_tu", "phap_ly")}
    col_a, col_b = (t["col.train"], t["col.new"]) if numeric else (t["col.share_train"], t["col.share_new"])
    rename = {"feature": t["col.feature"], "category": t["col.group"], "Value #A": col_a, "Value #B": col_b,
              "huong": t["col.trend"], "Value #C": t["col.change_pct"]}
    exclude = {"Time": True, "Time 1": True, "Time 2": True, "Time 3": True}
    if not numeric:
        exclude["Value #C"] = True
    value_props = ([{"id": "unit", "value": "none"}] if numeric
                   else [{"id": "unit", "value": "percentunit"}, {"id": "decimals", "value": 1}])
    # Bề rộng cột cố định: mặc định ~150 px/cột làm cột số canh phải lọt khỏi bảng ở 1280 px.
    widths = ({t["col.feature"]: 160, col_a: 110, col_b: 110, t["col.trend"]: 120, t["col.change_pct"]: 110}
              if numeric else
              {t["col.feature"]: 160, t["col.group"]: 180, col_a: 140, col_b: 120, t["col.trend"]: 120})
    overrides = [
        {"matcher": {"id": "byName", "options": col}, "properties": [{"id": "custom.width", "value": px}]}
        for col, px in widths.items()
    ] + [
        {"matcher": {"id": "byName", "options": t["col.feature"]},
         "properties": [{"id": "mappings", "value": [_name_mapping(names)]}]},
        {"matcher": {"id": "byRegexp", "options": f"^({re.escape(col_a)}|{re.escape(col_b)})$"},
         "properties": value_props},
        {"matcher": {"id": "byName", "options": t["col.change_pct"]},
         "properties": [{"id": "unit", "value": "percentunit"}, {"id": "decimals", "value": 1},
                        {"id": "thresholds", "value": {"mode": "absolute", "steps": _steps(0.10, 0.20)}},
                        SHIFT_CELL]},
    ]
    return {
        "type": "table", "title": t["drift.num_title" if numeric else "drift.cat_title"],
        "description": t["drift.num_desc" if numeric else "drift.cat_desc"],
        "datasource": DS, "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "targets": targets,
        "transformations": [
            {"id": "joinByField", "options": {"byField": "feature", "mode": "outer"}},
            {"id": "organize", "options": {"excludeByName": exclude, "renameByName": rename,
                                           "indexByName": {"feature": 0, "category": 1, "Value #A": 2,
                                                           "Value #B": 3, "huong": 4, "Value #C": 5}}},
        ],
        "fieldConfig": {"defaults": {"custom": {"align": "auto", "minWidth": 50}}, "overrides": overrides},
        "options": {"showHeader": True, "cellHeight": "sm", "footer": {"show": False}},
    }


def uid(kind: str, lang: str) -> str:
    return UID[kind] if lang == "en" else f"{UID[kind]}-vi"


def switch_link(kind: str, lang: str) -> dict:
    text = TEXT[lang]
    return {
        "title": text["switch"], "tooltip": text["switch_tip"], "type": "link",
        "url": f"/d/{uid(kind, OTHER[lang])}", "icon": "external link",
        "keepTime": True, "includeVars": True, "targetBlank": False, "asDropdown": False, "tags": [],
    }


def ds_variable(lang: str) -> dict:
    return {"name": "DS_PROMETHEUS", "type": "datasource", "query": "prometheus",
            "current": {}, "hide": 0, "label": TEXT[lang]["data_source"]}


def dashboard(kind: str, lang: str, panels: list, tags: list, refresh: str, time_from: str,
              variables: list) -> dict:
    return {
        "uid": uid(kind, lang),
        "title": TEXT[lang][f"{kind}.title"],
        "tags": tags + [lang],
        "timezone": "browser",
        "schemaVersion": 39,
        "version": 2,
        "refresh": refresh,
        "time": {"from": time_from, "to": "now"},
        "links": [switch_link(kind, lang)],
        "templating": {"list": variables},
        "panels": [_with_no_value(panel, lang) for panel in panels],
    }


# Grafana không có giao diện tiếng Việt (12.1.1 chỉ có 20 ngôn ngữ), nên chữ do Grafana tự vẽ
# như "No data" hay đơn vị "days" giữ tiếng Anh. Chữ thay cho "No data" thì đặt được theo
# từng panel; đơn vị thời gian thì bản VI tự đổi ra ngày (xem drift.last).
def _with_no_value(panel: dict, lang: str) -> dict:
    panel.setdefault("fieldConfig", {"defaults": {}, "overrides": []})["defaults"]["noValue"] = TEXT[lang]["no_data"]
    return panel


# ----------------------------------------------------------------------------- API
def api_target(expr: str, legend: str, ref: str) -> dict:
    return {"expr": expr, "legendFormat": legend, "refId": ref, "datasource": DS}


def api_panel(pid, title, desc, x, y, h, targets, unit, red=None, soft_max=None) -> dict:
    steps = [{"color": "green", "value": None}]
    if red is not None:
        steps.append({"color": "red", "value": red})
    custom = {"lineWidth": 2, "fillOpacity": 8, "showPoints": "never"}
    if soft_max is not None:
        # Không có lỗi thì chuỗi toàn 0 và Grafana tự giãn trục tới 10000%. Ghim đáy 0 và để
        # mặc định tới soft_max; giá trị vượt soft_max thì trục tự giãn theo.
        custom.update(axisSoftMin=0, axisSoftMax=soft_max, thresholdsStyle={"mode": "line"})
    return {
        "id": pid, "title": title, "type": "timeseries",
        "gridPos": {"h": h, "w": 12, "x": x, "y": y},
        "description": desc, "datasource": DS, "targets": targets,
        "fieldConfig": {"defaults": {
            "unit": unit,
            "custom": custom,
            "thresholds": {"mode": "absolute", "steps": steps},
        }, "overrides": []},
        "options": {"legend": {"displayMode": "table", "placement": "bottom", "calcs": ["lastNotNull", "max"]},
                    "tooltip": {"mode": "multi", "sort": "desc"}},
    }


def api_dashboard(lang: str) -> dict:
    t = TEXT[lang]
    sel = 'job="housing-api",namespace=~"$namespace"'
    latency = ('histogram_quantile({q}, sum by (le) (rate(http_request_duration_seconds_bucket'
               '{{' + sel + ',handler="/predict"}}[5m])))')
    pods = 'namespace=~"$namespace",container!="",pod=~"housing-.*"'
    panels = [
        api_panel(1, t["api.latency"], t["api.latency_desc"], 0, 0, 9, [
            api_target(latency.format(q="0.50"), "p50", "A"),
            api_target(latency.format(q="0.95"), "p95", "B"),
            api_target(latency.format(q="0.99"), "p99", "C"),
        ], "s", red=1),
        api_panel(2, t["api.rate"], t["api.rate_desc"], 12, 0, 9, [
            api_target(f"sum by (handler) (rate(http_requests_total{{{sel}}}[5m]))", "{{handler}}", "A"),
        ], "reqps"),
        api_panel(3, t["api.errors"], t["api.errors_desc"], 0, 9, 8, [
            api_target('housing:api_error_ratio5m{namespace=~"$namespace"}', "{{namespace}}", "A"),
        ], "percentunit", red=0.05, soft_max=0.1),
        api_panel(4, t["api.status"], t["api.status_desc"], 12, 9, 8, [
            api_target(f"sum by (status) (rate(http_requests_total{{{sel}}}[5m]))", "{{status}}", "A"),
        ], "reqps"),
        api_panel(5, t["api.cpu"], t["api.cpu_desc"], 0, 17, 8, [
            api_target(f"sum by (pod) (rate(container_cpu_usage_seconds_total{{{pods}}}[5m]))", "{{pod}}", "A"),
        ], "short"),
        api_panel(6, t["api.mem"], t["api.mem_desc"], 12, 17, 8, [
            api_target(f"sum by (pod) (container_memory_working_set_bytes{{{pods}}})", "{{pod}}", "A"),
        ], "bytes"),
    ]
    namespace = {
        "name": "namespace", "type": "query", "datasource": DS,
        "query": 'label_values(http_requests_total{job="housing-api"}, namespace)',
        "includeAll": True, "multi": True, "current": {"text": "All", "value": "$__all"},
        "refresh": 2, "label": t["environment"],
    }
    return dashboard("api", lang, panels, ["housing", "mlops", "T11"], "30s", "now-1h",
                     [ds_variable(lang), namespace])


# --------------------------------------------------------------------------- Drift
def target(expr, legend=None, instant=False, ref="A"):
    out = {"datasource": DS, "expr": expr, "refId": ref}
    if legend:
        out["legendFormat"] = legend
    if instant:
        out["instant"] = True
    return out


def stat(title, expr, gx, gy, gw, gh, unit=None, mappings=None, steps=None, text_size=36, description=None):
    fc = {"unit": unit} if unit else {}
    if mappings:
        fc["mappings"] = mappings
    fc["thresholds"] = {"mode": "absolute",
                        "steps": steps or [{"color": "text", "value": None}]}
    panel = {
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
    if description:
        panel["description"] = description
    return panel


def last_check_tile(lang: str) -> dict:
    """Thời gian từ lần đo drift gần nhất; vàng sau 30 ngày, đỏ sau 45 ngày.

    Bản EN dùng đơn vị giây có sẵn (Grafana tự hiện "days"/"hours"). Grafana không dịch đơn vị
    sang tiếng Việt, nên bản VI chia sẵn ra ngày và dùng hậu tố "ngày".
    """
    expr = "time() - max(housing_drift_last_detection_timestamp_seconds)"
    if lang == "en":
        return stat(TEXT[lang]["drift.last"], expr, 6, 0, 6, 5, unit="s", text_size=28,
                    steps=[{"color": "green", "value": None},
                           {"color": "yellow", "value": 30 * 86400},
                           {"color": "red", "value": 45 * 86400}])
    panel = stat(TEXT[lang]["drift.last"], f"({expr}) / 86400", 6, 0, 6, 5, unit="suffix: ngày", text_size=28,
                 steps=[{"color": "green", "value": None},
                        {"color": "yellow", "value": 30},
                        {"color": "red", "value": 45}])
    panel["fieldConfig"]["defaults"]["decimals"] = 1
    return panel


# Lệch giá trung vị, hiện dạng "Tăng 1,7%" / "Giảm 3,2%" / "Không đổi 0,0%". Chiều nằm ở nhãn
# (label_replace -> legend), số luôn dương. Ngưỡng màu theo chiều: tăng vàng 10% / đỏ 20%, giảm
# vàng 10% / đỏ 15% — mức tương đương PSI 0,10 (giá dịch đều khoảng +20% / −15%), đo trên dữ liệu
# thật khi chốt ngưỡng.
FLAT_BELOW = 0.0005          # dưới 0,05% coi là không đổi (hiện 0,0%)


def _steps(yellow: float, red: float) -> list[dict]:
    return [{"color": "green", "value": None}, {"color": "yellow", "value": yellow}, {"color": "red", "value": red}]


def shift_tile(title: str, metric: str, x: int, lang: str, series: str) -> dict:
    """Giá căn giữa: lúc train, tin mới, và chiều + mức lệch ("Tăng 1,7%"). PSI không có chiều."""
    t = TEXT[lang]
    value = f"max({metric})"
    trend = (f'label_replace({value} > {FLAT_BELOW}, "huong", "{t["drift.up"]}", "", "")'
             f' or label_replace(-({value}) > {FLAT_BELOW}, "huong", "{t["drift.down"]}", "", "")'
             f' or label_replace(abs({value}) <= {FLAT_BELOW}, "huong", "{t["drift.flat"]}", "", "")')
    price = 'max(housing_drift_median_price_ty{{series="{series}",window="{window}"}})'
    panel = stat(title, "", x, 5, 6, 7, unit="percentunit", steps=_steps(0.10, 0.20), text_size=24,
                 description=t["drift.shift_desc"])
    panel["targets"] = [
        dict(target(price.format(series=series, window="reference"), t["drift.then"], instant=True), refId="A"),
        dict(target(price.format(series=series, window="current"), t["drift.now"], instant=True), refId="B"),
        dict(target(trend, "{{huong}}", instant=True), refId="C"),
    ]
    # Ba hàng xếp dọc ("Lúc train 4,80 tỷ" / "Tin mới 4,80 tỷ" / "Không đổi 0,0%"), chữ màu thay cho nền
    # màu: ba cột cạnh nhau trong ô rộng 6 thì chật.
    panel["options"].update(textMode="value_and_name", justifyMode="auto", orientation="horizontal",
                            colorMode="value")
    panel["options"]["text"] = {"titleSize": 14, "valueSize": 22}
    panel["fieldConfig"]["defaults"]["decimals"] = 1
    price_props = [{"id": "unit", "value": f'suffix: {t["unit.bn"]}'}, {"id": "decimals", "value": 2},
                   {"id": "color", "value": {"mode": "fixed", "fixedColor": "text"}}]
    panel["fieldConfig"]["overrides"] = [
        {"matcher": {"id": "byName", "options": t["drift.then"]}, "properties": price_props},
        {"matcher": {"id": "byName", "options": t["drift.now"]}, "properties": price_props},
        {"matcher": {"id": "byName", "options": t["drift.down"]},
         "properties": [{"id": "thresholds", "value": {"mode": "absolute", "steps": _steps(0.10, 0.15)}}]},
    ]
    return panel


DATE_UNIT = "time:DD/MM/YYYY"   # Grafana nhận mili giây, nên truy vấn nhân 1000


def cutoff_tile(lang: str) -> dict:
    t = TEXT[lang]
    panel = stat(t["drift.cutoff"], 'max(housing_drift_window_timestamp_seconds{point="cutoff"}) * 1000',
                 0, 24, 5, 4, unit=DATE_UNIT, text_size=20, description=t["drift.cutoff_desc"])
    panel["options"]["colorMode"] = "none"
    return panel


def window_tile(lang: str, group: str, x: int) -> dict:
    """Một nhóm tin: từ ngày, đến ngày, số tin (ba giá trị cạnh nhau trong một ô)."""
    t = TEXT[lang]
    ts = "max(housing_drift_window_timestamp_seconds{{point=\"{group}_{edge}\"}}) * 1000"
    targets = [
        dict(target(ts.format(group=group, edge="start"), t["drift.from"], instant=True), refId="A"),
        dict(target(ts.format(group=group, edge="end"), t["drift.to"], instant=True), refId="B"),
        dict(target(f'max(housing_drift_window_rows{{window="{group}"}})', t["drift.count"], instant=True), refId="C"),
    ]
    title = t["drift.ref_window" if group == "reference" else "drift.cur_window"]
    panel = stat(title, "", x, 24, 19 // 2 + (1 if group == "current" else 0), 4, text_size=17,
                 description=t["drift.window_desc"])
    panel["targets"] = targets
    panel["options"].update(colorMode="none", textMode="value_and_name", justifyMode="center", orientation="vertical")
    panel["options"]["text"]["titleSize"] = 13
    panel["fieldConfig"]["overrides"] = [
        {"matcher": {"id": "byRegexp", "options": f'^({re.escape(t["drift.from"])}|{re.escape(t["drift.to"])})$'},
         "properties": [{"id": "unit", "value": DATE_UNIT}]},
        {"matcher": {"id": "byName", "options": t["drift.count"]},
         "properties": [{"id": "unit", "value": "locale"}, {"id": "decimals", "value": 0}]},
    ]
    return panel


def distribution_chart(lang: str, feature: str, x: int, y: int) -> dict:
    """Phân bố một đặc điểm nhóm: 5 nhóm nhiều tin nhất lúc train + phần còn lại, mỗi nhóm hai
    cột (% tin lúc train, % tin mới). Thay cho bảng 'nhóm phổ biến nhất' (một nhóm không đủ
    để thấy phân bố của cột có hàng trăm giá trị như phường)."""
    t = TEXT[lang]
    metric = "housing_drift_feature_category_share"
    targets = [
        # `display` = tên có dấu (dự án), `category` = khoá; trục hiện display, nối hai truy vấn theo khoá.
        _instant_table(f'max by (category, display, rank) ({metric}{{feature="{feature}",window="reference"}})', "A"),
        _instant_table(f'max by (category) ({metric}{{feature="{feature}",window="current"}})', "B"),
    ]
    return {
        "type": "barchart", "title": t[f"dist.{feature}"], "description": t["dist.desc"],
        "datasource": DS, "gridPos": {"x": x, "y": y, "w": 12, "h": 9},
        "targets": targets,
        "transformations": [
            {"id": "joinByField", "options": {"byField": "category", "mode": "outer"}},
            {"id": "convertFieldType", "options": {"conversions": [
                {"targetField": "rank", "destinationType": "number"}]}},
            {"id": "sortBy", "options": {"sort": [{"field": "rank", "desc": False}]}},
            {"id": "organize", "options": {
                "excludeByName": {"Time": True, "Time 1": True, "Time 2": True, "rank": True, "category": True},
                "renameByName": {"Value #A": t["dist.train"], "Value #B": t["dist.new"]}}},
        ],
        "fieldConfig": {"defaults": {
            "unit": "percentunit", "decimals": 1, "min": 0,
            "custom": {"fillOpacity": 85, "lineWidth": 0, "gradientMode": "none", "axisPlacement": "auto"},
        }, "overrides": [
            {"matcher": {"id": "byName", "options": "display"},
             "properties": [{"id": "mappings", "value": [{"type": "value", "options": {
                 "__rest__": {"text": t["dist.rest"], "index": 0}}}]}]},
            {"matcher": {"id": "byName", "options": t["dist.train"]},
             "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": "#8AB8FF"}}]},
            {"matcher": {"id": "byName", "options": t["dist.new"]},
             "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": "#FF9830"}}]},
        ]},
        "options": {"orientation": "horizontal", "xField": "display", "showValue": "always",
                    "groupWidth": 0.75, "barWidth": 0.9, "xTickLabelMaxLength": 24,
                    "legend": {"displayMode": "list", "placement": "bottom", "showLegend": True},
                    "tooltip": {"mode": "multi", "sort": "none"}, "text": {"valueSize": 11}},
    }


GATE_STEPS = [{"color": "green", "value": None},
              {"color": "yellow", "value": WATCH},
              {"color": "red", "value": GATE}]


def drift_dashboard(lang: str) -> dict:
    t = TEXT[lang]
    panels = [
        # Bốn ô = đúng các yếu tố của quyết định drift. Ô "số feature PSI ≥ 0,2" đã bỏ: theo
        # quy tắc schema 2 nó không quyết định gì, lại hiện số cam cạnh "Không drift" gây hiểu
        # nhầm; chẩn đoán theo feature đã có ở biểu đồ thanh bên dưới. Metric vẫn được API xuất.
        stat(t["drift.status"], "max(housing_drift_detected)", 0, 0, 6, 5,
             mappings=[{"type": "value", "options": {
                 "0": {"text": t["drift.no"], "color": "green", "index": 0},
                 "1": {"text": t["drift.yes"], "color": "red", "index": 1}}}],
             steps=[{"color": "green", "value": None}, {"color": "red", "value": 1}]),
        last_check_tile(lang),
        stat(t["drift.actual"], "max(housing_target_drift_psi)", 12, 0, 6, 5, steps=GATE_STEPS),
        stat(t["drift.predicted"], "max(housing_prediction_drift_psi)", 18, 0, 6, 5, steps=GATE_STEPS),
        # Hàng thứ hai: cách đọc PSI, và giá đang lệch bao nhiêu % (ngay dưới hai ô PSI).
        {
            "type": "text", "title": t["drift.howto_title"],
            "gridPos": {"x": 0, "y": 5, "w": 12, "h": 7},
            "options": {"mode": "markdown", "content": t["drift.howto"]},
        },
        shift_tile(t["drift.shift_actual"], "housing_target_median_shift_ratio", 12, lang, "actual"),
        shift_tile(t["drift.shift_predicted"], "housing_prediction_median_shift_ratio", 18, lang, "predicted"),
        {
            "type": "timeseries", "title": t["drift.decision"], "description": t["drift.decision_desc"],
            "datasource": DS, "gridPos": {"x": 0, "y": 12, "w": 14, "h": 12},
            "fieldConfig": {"defaults": {
                "custom": {"drawStyle": "line", "lineWidth": 2, "fillOpacity": 10,
                           "showPoints": "auto", "spanNulls": True,
                           "thresholdsStyle": {"mode": "line+area"}},
                "min": 0,   # không ghim số chữ số: trục cao thì 3 chữ số làm lặp nhãn (0.005, 0.005…)
                "thresholds": {"mode": "absolute", "steps": GATE_STEPS},
            }, "overrides": []},
            "options": {"legend": {"displayMode": "list", "placement": "bottom"},
                        "tooltip": {"mode": "multi"}},
            "targets": [
                target("max(housing_target_drift_psi)", t["drift.legend_actual"]),
                target("max(housing_prediction_drift_psi)", t["drift.legend_predicted"], ref="B"),
            ],
        },
        {
            "type": "bargauge", "title": t["drift.per_feature"], "description": t["drift.per_feature_desc"],
            "datasource": DS, "gridPos": {"x": 14, "y": 12, "w": 10, "h": 12},
            "fieldConfig": {"defaults": {
                "min": 0, "decimals": 3,
                "thresholds": {"mode": "absolute", "steps": [
                    {"color": "green", "value": None},
                    {"color": "yellow", "value": 0.1},
                    {"color": "orange", "value": FEATURE_PSI}]},
            }, "overrides": [
                {"matcher": {"id": "byName", "options": code},
                 "properties": [{"id": "displayName", "value": name}]}
                for code, name in FEATURE_NAMES[lang].items()
            ]},
            # Tên đặt trên thanh: tên dài ("Số phòng ngủ") không bị cắt trên màn hẹp.
            "options": {"displayMode": "gradient", "orientation": "horizontal", "namePlacement": "top",
                        "text": {"titleSize": 13, "valueSize": 15},
                        "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                        "showUnfilled": True},
            "targets": [target("max by (feature) (housing_drift_feature_psi)", "{{feature}}")],
        },
        # Hàng cuối: lệch theo đơn vị của từng feature (chẩn đoán), để hiểu PSI theo feature.
        # Mỗi bảng một hàng, chiếm hết bề ngang: đặt cạnh nhau thì tiêu đề cột tiếng Việt bị cắt ở 1280 px.
        cutoff_tile(lang),
        window_tile(lang, "reference", 5),
        window_tile(lang, "current", 14),
        shift_table(lang, numeric=True, x=0, y=28, w=24, h=6),
        # Phân bố của 4 đặc điểm nhóm, 2 × 2.
        distribution_chart(lang, "phuong_group", 0, 34),
        distribution_chart(lang, "du_an_group", 12, 34),
        distribution_chart(lang, "chu_dau_tu", 0, 43),
        distribution_chart(lang, "phap_ly", 12, 43),
    ]
    return dashboard("drift", lang, panels, ["housing", "mlops", "T11", "drift"], "1m", "now-7d",
                     [ds_variable(lang)])


# ------------------------------------------------------------------ So sánh mô hình
# Kết quả THÍ NGHIỆM OFFLINE so sánh 6 mô hình theo thời gian (repo chính: docs/model-comparison, API xuất
# thành metric housing_model_* qua serving/model_comparison_metrics.py). Số tĩnh, không
# đổi theo thời gian, nên mọi query là instant + table và không có biểu đồ theo thời gian.
#
# Chỉ hiện đúng những gì khoá luận trình bày (Bảng 4.3 và bootstrap XGBoost–LightGBM ở mục 4.3.3), một
# màn hình, ba câu hỏi:
#   chọn mô hình nào, có hơn cách không dùng ML không -> 5 ô số
#   sáu mô hình xếp thế nào so với eval gate          -> cột ngang + vạch gate
#   đánh đổi độ chính xác / thời gian train            -> bảng rút gọn của Bảng 4.3
# Phân tích sâu hơn (theo nhóm giá, phường, tương quan phần dư...) nằm ở docs/model-comparison.
CMP_CHOSEN, CMP_RUNNER_UP = "XGBoost", "LightGBM"   # roles preferred / competitive_alternative
# Bản (mặc định hay tuned) mỗi mô hình dùng: chọn theo CV MAPE, như Bảng 4.3 của khoá luận.
SELECTED = 'selected="1"'
# max_mape của eval gate = MAPE của baseline không ML tốt nhất (configs/dataset_hcm.yaml repo chính).
GATE_MAPE = 12.1
BLUE = "#338ced"
MAPE_STEPS = [{"color": BLUE, "value": None}, {"color": "red", "value": GATE_MAPE}]

CMP_TEXT = {
    "en": {
        "compare.title": "Housing MLOps — Choosing the model: 6 algorithms compared",
        "cmp.banner": ("**Comparison run once on 01/01/2027 to choose the algorithm (thesis Table 4.3).** Six models "
                       "trained on listings before 01/12/2026 and scored on the December test set. These numbers do "
                       "not change when CT retrains: the live model's numbers are in the web app's version box and "
                       "the ops Training screen."),
        "cmp.chosen": "Chosen model", "cmp.chosen_desc": "Lowest CV MAPE of the six.",
        "cmp.mape": "Test MAPE", "cmp.mape_desc": "MAPE of the chosen model on the December test set.",
        "cmp.naive": "Non-ML baseline",
        "cmp.naive_desc": ("The project's median price per m² × floor area. The eval gate (MAPE ≤ 12.1%, "
                           "RMSE ≤ 1.25, R² ≥ 0.878) is set from it: a model must beat it to be promoted."),
        "cmp.rows": "Test set", "cmp.rows_fmt": "{{holdout_rows}} rows",
        "cmp.rows_desc": "Listings from 01/12/2026 on, never seen in training or tuning.",
        "cmp.vs": f"{CMP_CHOSEN} vs {CMP_RUNNER_UP}",
        "cmp.vs_desc": ("Paired bootstrap, 10,000 resamples: the 95% interval of the MAPE difference is "
                        "[−0.10; +0.36] points and contains 0, so the two are tied. The choice rests on CV MAPE."),
        "cmp.vs_a": f"{CMP_CHOSEN} better", "cmp.vs_tie": "Tie", "cmp.vs_b": f"{CMP_RUNNER_UP} better",
        "cmp.bars": "Test MAPE by model",
        "cmp.bars_desc": "Lower is better. Dashed line = eval gate (12.1%, the non-ML baseline). Red = fails the gate.",
        "cmp.table": "Accuracy and training time",
        "cmp.table_desc": ("Each model uses the variant (default or tuned) with the lower CV MAPE. "
                           "Train time is one fit on a 4-thread CPU."),
        "cmp.col_model": "Model", "cmp.col_cv": "CV MAPE %", "cmp.col_mape": "MAPE %", "cmp.col_rmse": "RMSE (bn)",
        "cmp.col_r2": "R²", "cmp.col_fit": "Train (s)", "cmp.col_gate": "Gate",
        "cmp.gate_ok": "✓ Pass", "cmp.gate_fail": "✗ Fail",
    },
    "vi": {
        "compare.title": "Housing MLOps — Chọn mô hình: so sánh 6 thuật toán",
        "cmp.banner": ("**So sánh 6 mô hình để chọn thuật toán, chạy một lần ngày 01/01/2027 (Bảng 4.3 khoá luận).** "
                       "Train trên tin đăng trước 01/12/2026, chấm trên test set tháng 12. Số ở đây không đổi khi CT "
                       "train lại: số của model đang chạy xem ở ô phiên bản trên web và màn Huấn luyện của ops."),
        "cmp.chosen": "Mô hình được chọn", "cmp.chosen_desc": "CV MAPE thấp nhất trong sáu mô hình.",
        "cmp.mape": "MAPE test", "cmp.mape_desc": "MAPE của mô hình được chọn trên test set tháng 12.",
        "cmp.naive": "Baseline không ML",
        "cmp.naive_desc": ("Giá/m² trung vị của dự án × diện tích. Eval gate (MAPE ≤ 12,1%, RMSE ≤ 1,25, "
                           "R² ≥ 0,878) đặt theo mốc này: mô hình phải hơn nó mới được promote."),
        "cmp.rows": "Test set", "cmp.rows_fmt": "{{holdout_rows}} tin",
        "cmp.rows_desc": "Tin đăng từ 01/12/2026, không dùng khi train hay tuning.",
        "cmp.vs": f"{CMP_CHOSEN} so với {CMP_RUNNER_UP}",
        "cmp.vs_desc": ("Bootstrap cặp 10.000 lần: khoảng tin cậy 95% của chênh lệch MAPE là [−0,10; +0,36] điểm, "
                        "chứa 0, nên hai mô hình ngang nhau. Chọn theo CV MAPE."),
        "cmp.vs_a": f"{CMP_CHOSEN} tốt hơn", "cmp.vs_tie": "Ngang nhau", "cmp.vs_b": f"{CMP_RUNNER_UP} tốt hơn",
        "cmp.bars": "MAPE test theo mô hình",
        "cmp.bars_desc": "Thấp hơn là tốt hơn. Vạch đứt = eval gate (12,1%, baseline không ML). Đỏ = không qua gate.",
        "cmp.table": "Độ chính xác và thời gian train",
        "cmp.table_desc": ("Mỗi mô hình dùng bản (mặc định hay tuned) có CV MAPE thấp hơn. Thời gian train là một "
                           "lần fit trên CPU 4 luồng."),
        "cmp.col_model": "Mô hình", "cmp.col_cv": "CV MAPE %", "cmp.col_mape": "MAPE %", "cmp.col_rmse": "RMSE (tỷ)",
        "cmp.col_r2": "R²", "cmp.col_fit": "Train (s)", "cmp.col_gate": "Gate",
        "cmp.gate_ok": "✓ Đạt", "cmp.gate_fail": "✗ Không đạt",
    },
}
for _lang in LANGS:
    TEXT[_lang].update(CMP_TEXT[_lang])
UID["compare"] = "housing-mlops-compare"


def _by_name(name: str, *props) -> dict:
    return {"matcher": {"id": "byName", "options": name}, "properties": list(props)}


def _prop(pid: str, value) -> dict:
    return {"id": pid, "value": value}


def _organize(rename: dict, exclude: tuple = (), order: list | None = None) -> dict:
    options = {"renameByName": rename, "excludeByName": {name: True for name in exclude}}
    if order:
        options["indexByName"] = {name: i for i, name in enumerate(order)}
    return {"id": "organize", "options": options}


TIME_COLS = ("Time", "Time 1", "Time 2", "Time 3", "Time 4", "Time 5", "Time 6", "Time 7", "Time 8", "Time 9")


def cmp_stat(title, desc, expr, x, w, unit=None, decimals=None, legend=None, text_mode="value",
             mappings=None) -> dict:
    defaults = {"color": {"mode": "fixed", "fixedColor": "text"}}
    if unit:
        defaults["unit"] = unit
    if decimals is not None:
        defaults["decimals"] = decimals
    if mappings:
        defaults["mappings"] = mappings
    return {
        "type": "stat", "title": title, "description": desc, "datasource": DS,
        "gridPos": {"x": x, "y": 2, "w": w, "h": 4},
        "targets": [target(expr, legend, instant=True)],
        "fieldConfig": {"defaults": defaults, "overrides": []},
        "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                    "colorMode": "none", "graphMode": "none", "textMode": text_mode, "justifyMode": "center",
                    "text": {"valueSize": 26}},
    }


def padded_labels(field: str) -> dict:
    """Barchart ngang của Grafana đo bề rộng trục thiếu vài px, nhãn dài nhất ("FT-Transformer") mất chữ
    đầu. Đệm hai khoảng trắng cỡ chữ số trước nhãn để phần bị cắt là khoảng trắng."""
    return _by_name(field, _prop("mappings", [{"type": "regex", "options": {
        "pattern": "(.+)", "result": {"text": "\u2007\u2007$1", "index": 0}}}]))


def mape_bars(lang) -> dict:
    """Cột ngang MAPE test, xếp tốt -> tệ; vạch đứt là eval gate, cột vượt gate đổi đỏ."""
    t = TEXT[lang]
    expr = f'max by (display) (housing_model_score{{{SELECTED},metric="holdout_mape"}})'
    return {
        "type": "barchart", "title": t["cmp.bars"], "description": t["cmp.bars_desc"], "datasource": DS,
        "gridPos": {"x": 0, "y": 6, "w": 10, "h": 10},
        "targets": [_instant_table(expr, "A")],
        "transformations": [
            {"id": "sortBy", "options": {"sort": [{"field": "Value", "desc": False}]}},
            _organize({"Value": "MAPE %"}, TIME_COLS),
        ],
        "fieldConfig": {"defaults": {
            "unit": "percent", "decimals": 2, "min": 0, "max": 15, "color": {"mode": "thresholds"},
            "thresholds": {"mode": "absolute", "steps": MAPE_STEPS},
            "custom": {"fillOpacity": 90, "lineWidth": 0, "gradientMode": "none",
                       "thresholdsStyle": {"mode": "dashed"}},
        }, "overrides": [padded_labels("display")]},
        "options": {"orientation": "horizontal", "xField": "display", "showValue": "always", "colorByField": "MAPE %",
                    "barWidth": 0.6, "barRadius": 0.1, "legend": {"showLegend": False, "displayMode": "list",
                                                                   "placement": "bottom"},
                    "tooltip": {"mode": "single", "sort": "none"}, "text": {"valueSize": 13}},
    }


def score_table(lang) -> dict:
    """Bảng 4.3 rút gọn (bỏ MAE): số để chữ thường, chỉ MAPE vượt gate và cột Gate có màu."""
    t = TEXT[lang]
    score = 'housing_model_score{{%s,metric="{m}"}}' % SELECTED
    cost = 'housing_model_cost{{metric="{m}"}}'
    queries = [("A", score.format(m="cv_mape_mean")), ("B", score.format(m="holdout_mape")),
               ("C", score.format(m="holdout_rmse")), ("D", score.format(m="holdout_r2")),
               ("E", cost.format(m="fit_seconds")), ("F", cost.format(m="gate_passed"))]
    names = {"A": t["cmp.col_cv"], "B": t["cmp.col_mape"], "C": t["cmp.col_rmse"], "D": t["cmp.col_r2"],
             "E": t["cmp.col_fit"], "F": t["cmp.col_gate"]}
    rename = {f"Value #{ref}": name for ref, name in names.items()}
    rename["display"] = t["cmp.col_model"]
    return {
        "type": "table", "title": t["cmp.table"], "description": t["cmp.table_desc"], "datasource": DS,
        "gridPos": {"x": 10, "y": 6, "w": 14, "h": 10},
        "targets": [_instant_table(f"max by (display) ({expr})", ref) for ref, expr in queries],
        "transformations": [
            {"id": "joinByField", "options": {"byField": "display", "mode": "outer"}},
            {"id": "sortBy", "options": {"sort": [{"field": "Value #A", "desc": False}]}},
            _organize(rename, TIME_COLS, ["display"] + [f"Value #{r}" for r in names]),
        ],
        "fieldConfig": {"defaults": {"custom": {"align": "right", "minWidth": 60, "cellOptions": {"type": "auto"}}},
                        "overrides": [
            _by_name(t["cmp.col_model"], _prop("custom.align", "left"), _prop("custom.width", 150)),
            _by_name(t["cmp.col_cv"], _prop("decimals", 2), _prop("unit", "percent")),
            _by_name(t["cmp.col_mape"], _prop("decimals", 2), _prop("unit", "percent"),
                     _prop("custom.cellOptions", {"type": "color-text"}), _prop("color", {"mode": "thresholds"}),
                     _prop("thresholds", {"mode": "absolute", "steps": [{"color": "text", "value": None},
                                                                        {"color": "red", "value": GATE_MAPE}]})),
            _by_name(t["cmp.col_rmse"], _prop("decimals", 3)),
            _by_name(t["cmp.col_r2"], _prop("decimals", 3)),
            _by_name(t["cmp.col_fit"], _prop("decimals", 1)),
            _by_name(t["cmp.col_gate"],
                     _prop("custom.cellOptions", {"type": "color-text"}), _prop("custom.width", 110),
                     _prop("mappings", [{"type": "value", "options": {
                         "1": {"text": t["cmp.gate_ok"], "color": "green", "index": 0},
                         "0": {"text": t["cmp.gate_fail"], "color": "red", "index": 1}}}])),
        ]},
        "options": {"showHeader": True, "cellHeight": "md", "footer": {"show": False}},
    }


def compare_dashboard(lang: str) -> dict:
    t = TEXT[lang]
    chosen = 'housing_model_score{{chosen="1",metric="{m}"}}'
    pair = f'housing_model_pair{{model_a="{CMP_CHOSEN}",model_b="{CMP_RUNNER_UP}",stat="STAT"}}'
    verdict = f'sgn({pair.replace("STAT", "ci95_low")}) + ignoring(stat) sgn({pair.replace("STAT", "ci95_high")})'
    vs_map = [{"type": "value", "options": {
        "-2": {"text": t["cmp.vs_a"], "index": 0}, "-1": {"text": t["cmp.vs_tie"], "index": 1},
        "0": {"text": t["cmp.vs_tie"], "index": 2}, "1": {"text": t["cmp.vs_tie"], "index": 3},
        "2": {"text": t["cmp.vs_b"], "index": 4}}}]
    panels = [
        {"type": "text", "title": "", "gridPos": {"x": 0, "y": 0, "w": 24, "h": 2}, "transparent": True,
         "options": {"mode": "markdown", "content": t["cmp.banner"]}},
        cmp_stat(t["cmp.chosen"], t["cmp.chosen_desc"], "max by (chosen) (housing_model_comparison_info)", 0, 5,
                 legend="{{chosen}}", text_mode="name"),
        cmp_stat(t["cmp.mape"], t["cmp.mape_desc"], f"max({chosen.format(m='holdout_mape')})", 5, 4,
                 unit="percent", decimals=2),
        cmp_stat(t["cmp.naive"], t["cmp.naive_desc"],
                 'max(housing_model_naive_baseline{best="1",metric="mape"})', 9, 5, unit="percent", decimals=2),
        cmp_stat(t["cmp.rows"], t["cmp.rows_desc"], "max by (holdout_rows) (housing_model_comparison_info)",
                 14, 4, legend=t["cmp.rows_fmt"], text_mode="name"),
        cmp_stat(t["cmp.vs"], t["cmp.vs_desc"], verdict, 18, 6, mappings=vs_map),
        mape_bars(lang),
        score_table(lang),
    ]
    return dashboard("compare", lang, panels, ["housing", "mlops", "model-comparison"], "", "now-1h",
                     [ds_variable(lang)])


# ---------------------------------------------------------------------------- YAML
HEADERS = {
    "api": """# Dashboard Grafana cho API (T11), hai bản EN/VI. Sidecar của kube-prometheus-stack tự
# nạp mọi ConfigMap mang nhãn grafana_dashboard="1", mỗi khoá data là một dashboard.
#
# PromQL dùng đúng nhãn do API phát ra, đã kiểm chứng bằng cách chạy API rồi đọc
# /metrics chứ không đoán: handler, method, le cho histogram; thêm status cho counter.
""",
    "drift": """# Dashboard Grafana cho Data Drift (T11), hai bản EN/VI.
#
# Metric do DriftCollector trong API phát ra; nó chỉ ĐỌC drift/latest.json trên S3 chứ
# không tự tính drift. Mọi pod đọc cùng một file nên giá trị là toàn cục — dùng max()
# để gộp replica thay vì vẽ chồng nhiều đường giống hệt nhau.
#
# Tách khỏi dashboard API vì hai thứ trả lời hai câu khác nhau: dashboard kia hỏi
# "dịch vụ có khoẻ không", dashboard này hỏi "dữ liệu còn giống lúc train không".
""",
}
HEADERS["compare"] = """# Dashboard Grafana so sánh 6 mô hình theo thời gian (XGBoost, LightGBM, CatBoost, MLP, LSTM,
# FT-Transformer), hai bản EN/VI, chỉ hiện những gì Bảng 4.3 của khoá luận trình bày. Mỗi mô hình dùng
# bản có CV MAPE thấp hơn (nhãn selected="1").
#
# Số là kết quả THÍ NGHIỆM OFFLINE (docs/model-comparison ở repo chính), API đọc file
# serving/model_comparison.json và xuất thành metric housing_model_*. Số tĩnh: mọi panel là
# instant query, không vẽ theo thời gian. Model đang serve có số riêng ở GET /model.
"""
BUILDERS = {"api": api_dashboard, "drift": drift_dashboard, "compare": compare_dashboard}


def render(kind: str) -> str:
    out = [HEADERS[kind],
           "# SINH BỞI observability/scripts/gen_dashboards.py — không sửa tay.\n",
           "apiVersion: v1\nkind: ConfigMap\nmetadata:\n",
           f"  name: grafana-dashboard-housing-{kind}\n  namespace: observability\n",
           '  labels:\n    grafana_dashboard: "1"\ndata:\n']
    for lang in LANGS:
        key = f"housing-{kind}.json" if lang == "en" else f"housing-{kind}-vi.json"
        body = json.dumps(BUILDERS[kind](lang), ensure_ascii=False, indent=2)
        out.append(f"  {key}: |\n" + "\n".join("    " + line for line in body.splitlines()) + "\n")
    return "".join(out)


def main() -> None:
    for kind in BUILDERS:
        path = ROOT / "observability" / f"grafana-dashboard-housing-{kind}.yaml"
        path.write_text(render(kind), encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
