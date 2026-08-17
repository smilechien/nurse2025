# main.py — nurseratio2025.asp Python 版
# 結果頁提供兩顆按鈕切換：內聚係數圖 / 輪廓分數圖

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse
from pathlib import Path
import html as html_lib
from urllib.parse import urlencode
import math
import json

app = FastAPI()

# 資料檔：請放在 main.py 同一層
DATA_FILE = Path(__file__).resolve().parent / "nurseratio2025.txt"


# ---------- helpers ----------

def smart_split(s: str):
    """
    模擬 ASP SmartSplit：
    優先 tab，其次逗號/分號，最後空白（多空白合併）。
    """
    s = s.strip()
    if "\t" in s:
        sep = "\t"
    elif "," in s:
        sep = ","
    elif ";" in s:
        sep = ";"
    else:
        s = s.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
        while "  " in s:
            s = s.replace("  ", " ")
        sep = " "
    if not s:
        return []
    return s.split(sep)


def to_num(x):
    """模擬 ASP ToNum：轉 float，失敗則 0。"""
    try:
        return float(x)
    except Exception:
        return 0.0


def read_data_file():
    """讀取 nurseratio2025.txt，UTF-8，切成行"""
    try:
        text = DATA_FILE.read_text(encoding="utf-8")
    except Exception:
        return None
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text.split("\n")


def render_error(message: str) -> HTMLResponse:
    """單純錯誤頁面"""
    html = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head><meta charset="UTF-8"><title>錯誤</title></head>
<body style="font-family:Arial,sans-serif;background:#eee;padding:40px;font-size:20px;">
  <p>{html_lib.escape(message)}</p>
  <p><a href="/">🔙 返回</a></p>
</body>
</html>"""
    return HTMLResponse(content=html)


# ---------- 首頁表單（原 ASP isSubmitted = False） ----------

FORM_HTML = """<!DOCTYPE html>
<html lang="zh-Hant" xmlns="http://www.w3.org/1999/xhtml">
<head>
  <meta charset="UTF-8" />
  <title>iHELP system – Scatter Plot with Highlight</title>
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />

  <style>
    body { background:#eee; }
    .summary-text { font-size:24px; line-height:1.8; margin-bottom:10px; }
    .summary-section { margin:20px 0 10px; }
    fieldset { padding:20px; border:2px solid #ccc; border-radius:10px; }
    .controls { display:flex; align-items:center; gap:12px; margin-top:18px; flex-wrap:wrap; }
    .btn {
      font-size:1.1em; padding:10px 20px;
      color:#fff; border:0; border-radius:5px;
      cursor:pointer; text-decoration:none; display:inline-block;
    }
    .btn-blue { background:#2196F3; }
    .btn-orange { background:#FF9800; }
    .btn-green { background:#008000; }
  </style>
</head>
<body>
  <form action="/" method="post" style="max-width:860px; margin:30px auto; font-size:1.2em; font-family:Arial,sans-serif;">
    <fieldset>
      <legend style="font-size:1.4em; font-weight:bold;">護病比的評估</legend>

      <div style="text-align:center; font-size:24px;">
        <label>醫院層級:</label>
        <input type="radio" id="center" name="hospital" value="1" checked style="transform:scale(1.5); margin-right:6px;">
        <label for="center">醫學中心</label>&nbsp;&nbsp;
        <input type="radio" id="region" name="hospital" value="2" style="transform:scale(1.5); margin-right:6px;">
        <label for="region">區域醫院</label>&nbsp;&nbsp;
        <input type="radio" id="local"  name="hospital" value="3" style="transform:scale(1.5); margin-right:6px;">
        <label for="local">地區醫院</label>
      </div><br>

      <label>12個月護病比:</label>
      <textarea id="nurseratio" name="nurseratio"
        style="width:100%; height:120px; padding:10px; font-size:26px; background:#d4ffb2; color:#000;">6.4\t7\t7.1\t7.4\t7.3\t7.3\t7.3\t7.1\t7.2\t7.2\t7.3\t7.3</textarea>

      <div class="controls">
        <button type="submit" name="plot_type" value="cohesion"   class="btn btn-blue">畫內聚係數圖</button>
        <button type="submit" name="plot_type" value="silhouette" class="btn btn-orange">畫輪廓分數圖</button>
        <button type="submit" name="plot_type" value="IDcode"     class="btn btn-green">查醫院護病比</button>

        <label for="IDcode2">醫院健保碼:</label>
        <input type="text" id="IDcode2" name="IDcode2" value="0401180014" size="12"
               style="height: 60px; padding:10px; font-size:28px; background:#d4ffb2; color:#000;">
      </div>

      <input type="hidden" id="switch" name="switch" value="1">
    </fieldset>
  </form>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
async def show_form(request: Request):
    """
    GET：
      - 沒 query string → 顯示表單
      - 有 ?plot_type=... → 直接跑結果頁（支援 cohesion / silhouette / IDcode）
    """
    q = request.query_params
    plot_type = (q.get("plot_type") or "").lower()

    if not plot_type:
        return HTMLResponse(content=FORM_HTML)

    return await process(
        request=request,
        hospital=q.get("hospital", "1"),
        nurseratio=q.get("nurseratio", ""),
        plot_type=plot_type,
        IDcode2=q.get("IDcode2", ""),
        switch=q.get("switch", ""),
    )


# ---------- 表單送出處理（原 ASP isSubmitted = True） ----------

@app.post("/", response_class=HTMLResponse)
async def process(
    request: Request,
    hospital: str = Form("1"),
    nurseratio: str = Form(""),
    plot_type: str = Form("cohesion"),
    IDcode2: str = Form(""),
    switch: str = Form(""),
):
    original_plot_type = (plot_type or "").lower()
    metric_type = original_plot_type
    if metric_type not in ("cohesion", "silhouette"):
        metric_type = "cohesion"

    nnn = 12
    content = (nurseratio or "").strip()

    if not content and not IDcode2:
        return render_error("❌ No content provided.")

    content_list = smart_split(content) if content else []

    lines = read_data_file()
    if lines is None:
        return render_error("❌ Cannot open data file.")

    # ---------- 依 IDcode 取 12 個月數值 ----------
    kname = ""
    target_id = (IDcode2 or "").strip()

    if target_id:
        found_id = False
        for idx in range(1, len(lines)):  # 假設第 0 行是標頭
            line = lines[idx].strip()
            if not line:
                continue
            cols = line.split("\t")
            if len(cols) >= 17 and cols[0].strip().lower() == target_id.lower():
                kname = cols[-1].strip()
                content_list = [cols[j + 1].strip() for j in range(nnn)]
                content = "\t".join(content_list)
                found_id = True
                break
        if not found_id and not content_list:
            return render_error("IDcode does not exist in data")

    if not content_list:
        return render_error("❌ No content provided after ID lookup.")

    if len(content_list) != nnn:
        return render_error(f"❌ Not 12 time points. Got {len(content_list)}")

    target_arr = [to_num(x) for x in content_list]

    # ---------- 全體樣本依 cluster 計算距離 ----------
    sumdistance1 = sumdistance2 = sumdistance3 = 0.0
    mnum1 = mnum2 = mnum3 = 0

    for idx in range(1, len(lines)):
        line = lines[idx].strip()
        if not line:
            continue
        cols = line.split("\t")
        if len(cols) >= 17:
            sdist = 0.0
            for j in range(nnn):
                try:
                    val = to_num(cols[j + 1])
                except IndexError:
                    val = 0.0
                diff = val - target_arr[j]
                sdist += diff * diff
            if sdist > 0:
                d = math.sqrt(sdist)
                cluster = int(to_num(cols[16]))
                if cluster == 1:
                    sumdistance1 += d
                    mnum1 += 1
                elif cluster == 2:
                    sumdistance2 += d
                    mnum2 += 1
                elif cluster == 3:
                    sumdistance3 += d
                    mnum3 += 1

    a_i1 = round(sumdistance1 / mnum1, 4) if mnum1 > 0 else 0.0
    a_i2 = round(sumdistance2 / mnum2, 4) if mnum2 > 0 else 0.0
    a_i3 = round(sumdistance3 / mnum3, 4) if mnum3 > 0 else 0.0

    # ---------- 選擇醫院層級 ----------
    hospital = (hospital or "1").strip()
    if hospital == "1":
        sd_nurse = 9
        a_i = a_i1
        if a_i2 < a_i3:
            b_i = a_i2
            neighbor = 2
        else:
            b_i = a_i3
            neighbor = 3
        samplesize = mnum1
        hospitaltype = "醫學中心"
    elif hospital == "2":
        sd_nurse = 11
        a_i = a_i2
        if a_i1 < a_i3:
            b_i = a_i1
            neighbor = 1
        else:
            b_i = a_i3
            neighbor = 3
        samplesize = mnum2
        hospitaltype = "區域醫院"
    else:  # "3"
        sd_nurse = 13
        a_i = a_i3
        if a_i2 < a_i1:
            b_i = a_i2
            neighbor = 2
        else:
            b_i = a_i1
            neighbor = 1
        samplesize = mnum3
        hospitaltype = "地區醫院"

    max_value = max(a_i, b_i)
    if max_value == 0:
        sil_i = 0.0
    else:
        sil_i = (b_i - a_i) / max_value

    a_i = round(1.0 / (1.0 + a_i), 2) if a_i >= 0 else 0.0
    sil_i = round(sil_i, 2)
    targetmean = round(sum(target_arr) / len(target_arr), 2) if target_arr else 0.0

    # ---------- 抽出同層級醫院點 ----------
    norm_x = []
    norm_y = []
    norm_custom = []
    percentile = 0
    mnum = 0

    for idx in range(1, len(lines)):
        line = lines[idx].strip()
        if not line:
            continue
        cols = line.split("\t")
        if len(cols) >= 17 and cols[16].strip() == hospital:
            hosp_id = cols[0].strip()
            hosp_name = cols[-1].strip()

            mmean2 = to_num(cols[13]) if len(cols) > 13 else 0.0
            mai2 = to_num(cols[14]) if len(cols) > 14 else 0.0
            msil2 = to_num(cols[15]) if len(cols) > 15 else 0.0

            if mmean2 <= targetmean:
                percentile += 1
            mnum += 1

            if metric_type == "cohesion":
                norm_x.append(mai2)
            else:
                norm_x.append(msil2)
            norm_y.append(mmean2)
            norm_custom.append([hosp_name, hosp_id, mai2, msil2, mmean2])

    total = mnum
    percentile_h = round((percentile / total) * 100, 2) if total > 0 else 0.0

    # ---------- 兩種模式的網址 → 給按鈕用 ----------
    base_url = f"{request.url.scheme}://{request.url.netloc}{request.url.path}"

    params_common = {"hospital": hospital}
    if target_id:
        params_common["IDcode2"] = target_id
        params_common["switch"] = "Y"
    else:
        params_common["nurseratio"] = content

    params_coh = dict(params_common)
    params_coh["plot_type"] = "cohesion"

    params_sil = dict(params_common)
    params_sil["plot_type"] = "silhouette"

    weblink_coh = base_url + "?" + urlencode(params_coh, encoding="utf-8")
    weblink_sil = base_url + "?" + urlencode(params_sil, encoding="utf-8")

    # ---------- 圖標題 ----------
    if metric_type == "cohesion":
        mtitle = "均值 vs 內聚係數(縱座標類盒形圖;橫座標愈右=愈符常模)"
        xtitle = "內聚係數"
        ytitle = "均值"
        CC = a_i
    else:
        mtitle = "均值 vs 輪廓分數(縱座標類盒形圖;橫座標愈右=愈符常模)"
        xtitle = "輪廓分數"
        ytitle = "均值"
        CC = sil_i

    # ---------- Hover / 標籤 ----------
    if target_id:
        target_label = f"{kname} ({target_id})" if kname else target_id
        target_hover_label = "目標醫院"
    else:
        target_label = "自填 12 個月護病比"
        target_hover_label = "自填護病比"

    # ---------- 轉 JS ----------
    norm_x_js = json.dumps(norm_x)
    norm_y_js = json.dumps(norm_y)
    norm_custom_js = json.dumps(norm_custom, ensure_ascii=False)
    target_x_js = json.dumps(CC)
    target_y_js = json.dumps(targetmean)
    target_label_js = json.dumps(target_label, ensure_ascii=False)
    target_hover_label_js = json.dumps(target_hover_label, ensure_ascii=False)
    hospital_level_js = json.dumps(hospitaltype, ensure_ascii=False)
    sd_nurse_js = json.dumps(sd_nurse)

    kname_html = html_lib.escape(kname)
    content_html = html_lib.escape(content)
    hospitaltype_html = html_lib.escape(hospitaltype)
    weblink_coh_html = html_lib.escape(weblink_coh)
    weblink_sil_html = html_lib.escape(weblink_sil)

    # ---------- 結果頁 HTML ----------
    html = f"""<!DOCTYPE html>
<html lang="zh-Hant" xmlns="http://www.w3.org/1999/xhtml">
<head>
  <meta charset="UTF-8" />
  <title>iHELP system – Dashboard</title>
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />

  <style>
    body {{
      background:#f3f4f6;
      font-family: Arial, "Microsoft JhengHei", sans-serif;
      margin:0;
      padding:20px 0;
    }}
    .dashboard {{
      max-width:1200px;
      margin:0 auto;
      padding:10px 16px 40px;
      background:#ffffff;
      border-radius:12px;
      box-shadow:0 4px 12px rgba(0,0,0,0.08);
    }}
    .summary-section {{
      margin:10px 0 10px;
    }}
    .summary-section span {{
      font-size:32px;
    }}
    .metrics-grid {{
      display:flex;
      flex-wrap:wrap;
      gap:12px;
      margin:10px 0 20px;
    }}
    .metric-card {{
      flex:1 1 220px;
      background:#f9fafb;
      border-radius:10px;
      padding:10px 14px;
      box-shadow:0 1px 3px rgba(0,0,0,0.05);
    }}
    .metric-title {{
      font-size:14px;
      color:#6b7280;
      margin-bottom:4px;
    }}
    .metric-value {{
      font-size:24px;
      font-weight:bold;
      color:#111827;
    }}
    .metric-sub {{
      font-size:12px;
      color:#9ca3af;
    }}
    .summary-text {{
      font-size:18px;
      line-height:1.6;
      margin-bottom:4px;
    }}
    #plot {{
      width:100%;
      height:600px;
    }}
    .back-link {{
      display:inline-block;
      margin-top:10px;
      font-size:18px;
      text-decoration:none;
    }}
    .btn {{
      font-size:1.0em; padding:8px 16px;
      color:#fff; border-radius:5px;
      text-decoration:none; display:inline-block;
      margin-left:8px;
    }}
    .btn-blue {{ background:#2196F3; }}
    .btn-orange {{ background:#FF9800; }}
  </style>
</head>
<body>
  <div class="dashboard">
    <div class='summary-section'><strong><span>摘要表</span></strong></div>
    <div class='summary-text'>護病比層級：{hospitaltype_html}</div>
    <div class='summary-text'>護病比序列：
      <span style='color:red; font-weight:bold;'>{content_html}</span>
      {kname_html}
    </div>

    <div class='summary-text'>
      切換模式：
      <a href="{weblink_coh_html}" class="btn btn-blue">內聚係數圖</a>
      <a href="{weblink_sil_html}" class="btn btn-orange">輪廓分數圖</a>
    </div>

    <div class="metrics-grid">
      <div class="metric-card">
        <div class="metric-title">百分位</div>
        <div class="metric-value">{percentile_h}</div>
        <div class="metric-sub">位於同層級醫院中的百分位</div>
      </div>
      <div class="metric-card">
        <div class="metric-title">聚內係數契合度 (Cohesion)</div>
        <div class="metric-value">{a_i}</div>
        <div class="metric-sub">異常 &lt; 0.2</div>
      </div>
      <div class="metric-card">
        <div class="metric-title">輪廓分數契合度 (Silhouette)</div>
        <div class="metric-value">{sil_i}</div>
        <div class="metric-sub">異常 &lt; -0.2</div>
      </div>
      <div class="metric-card">
        <div class="metric-title">常模樣本數</div>
        <div class="metric-value">{samplesize}</div>
        <div class="metric-sub">同層級醫院樣本數</div>
      </div>
    </div>

    <a href="/" class="back-link">🔙 返回重新輸入</a>

    <div id="plot"></div>
  </div>

  <script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
  <script>
    var normX = {norm_x_js};
    var normY = {norm_y_js};
    var normCustom = {norm_custom_js};
    var targetX = {target_x_js};
    var targetY = {target_y_js};
    var targetLabel = {target_label_js};
    var targetHoverLabel = {target_hover_label_js};
    var hospitalLevel = {hospital_level_js};
    var sd_nurse = {sd_nurse_js};

    var targetCohesion = {a_i};
    var targetSilhouette = {sil_i};

    var allX = normX.slice();
    var allY = normY.slice();
    allX.push(targetX);
    allY.push(targetY);

    var nAll = allY.length;
    var meanX = allX.reduce(function(s, d) {{ return s + d; }}, 0) / Math.max(1, nAll);
    var meanY = allY.reduce(function(s, d) {{ return s + d; }}, 0) / Math.max(1, nAll);

    var varY = allY.reduce(function(sum, y) {{ return sum + Math.pow(y - meanY, 2); }}, 0) /
               Math.max(1, (nAll - 1));
    var sdY = Math.sqrt(varY);
    var ci95 = 1.96 * sdY / Math.sqrt(Math.max(1, nAll));
    var upperCI = meanY + ci95;
    var lowerCI = meanY - ci95;

    var traceNorm = {{
      x: normX,
      y: normY,
      mode: 'markers',
      type: 'scatter',
      name: '常模醫院',
      marker: {{
        size: 10,
        opacity: 0.8
      }},
      customdata: normCustom,
      hovertemplate:
        '醫院：%{{customdata[0]}}<br>' +
        '健保碼：%{{customdata[1]}}<br>' +
        '層級：' + hospitalLevel + '<br>' +
        '均值：%{{customdata[4]:.2f}}<br>' +
        '內聚係數：%{{customdata[2]:.2f}}<br>' +
        '輪廓分數：%{{customdata[3]:.2f}}<extra></extra>'
    }};

    var traceTarget = {{
      x: [targetX],
      y: [targetY],
      mode: 'markers+text',
      type: 'scatter',
      name: '目標點',
      marker: {{
        size: 14,
        color: 'red',
        symbol: 'star'
      }},
      text: [targetLabel],
      textposition: 'top center',
      hovertemplate:
        targetHoverLabel + '<br>' +
        '標籤：' + targetLabel + '<br>' +
        '均值：%{{y:.2f}}<br>' +
        '聚內係數契合度：' + targetCohesion.toFixed(2) + '<br>' +
        '輪廓分數契合度：' + targetSilhouette.toFixed(2) + '<extra></extra>'
    }};

    var shapes = [
      {{
        type: 'line',
        x0: meanX,
        x1: meanX,
        y0: 0,
        y1: 1,
        xref: 'x',
        yref: 'paper',
        line: {{
          color: 'red',
          width: 1.5,
          dash: 'dash'
        }}
      }},
      {{
        type: 'line',
        x0: 0,
        x1: 1,
        y0: meanY,
        y1: meanY,
        xref: 'paper',
        yref: 'y',
        line: {{
          color: 'red',
          width: 1.5,
          dash: 'dash'
        }}
      }},
      {{
        type: 'line',
        x0: 0,
        x1: 1,
        y0: upperCI,
        y1: upperCI,
        xref: 'paper',
        yref: 'y',
        line: {{
          color: 'red',
          width: 1.2,
          dash: 'dot'
        }}
      }},
      {{
        type: 'line',
        x0: 0,
        x1: 1,
        y0: lowerCI,
        y1: lowerCI,
        xref: 'paper',
        yref: 'y',
        line: {{
          color: 'red',
          width: 1.2,
          dash: 'dot'
        }}
      }},
      {{
        type: 'line',
        x0: 0,
        x1: 1,
        y0: sd_nurse,
        y1: sd_nurse,
        xref: 'paper',
        yref: 'y',
        line: {{
          color: 'rgba(0, 0, 0, 0.6)',
          width: 1.5,
          dash: 'dash'
        }}
      }}
    ];

    var layout = {{
      title: {{
        text: '{mtitle}',
        font: {{ size: 20 }}
      }},
      xaxis: {{
        title: '{xtitle}(Fit指標)',
        zeroline: false
      }},
      yaxis: {{
        title: '{ytitle}',
        zeroline: false
      }},
      hovermode: 'closest',
      margin: {{ l: 70, r: 20, t: 60, b: 70 }},
      shapes: shapes,
      legend: {{
        orientation: 'h',
        x: 0,
        y: 1.12
      }}
    }};

    Plotly.newPlot('plot', [traceNorm, traceTarget], layout);
  </script>
</body>
</html>
"""

    return HTMLResponse(content=html)
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)