import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# ── 페이지 설정 ──────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="COSMAX 시제품 안정성 대시보드",
    page_icon="🧴",
    layout="wide",
)

st.title("🧴 COSMAX 시제품 안정성 대시보드")

# ── 파일 업로드 ──────────────────────────────────────────────────────────────
uploaded = st.file_uploader(
    "엑셀 파일을 업로드하세요 (.xlsx)",
    type=["xlsx"],
    help="cosmax_day3_dummy_semantic.xlsx 파일을 업로드해주세요",
)

if uploaded is None:
    st.info("👆 위에서 엑셀 파일을 업로드하면 대시보드가 표시됩니다.")
    st.stop()

# ── 데이터 로드 ──────────────────────────────────────────────────────────────
@st.cache_data
def load_data(file):
    xl = pd.ExcelFile(file)
    info = pd.read_excel(xl, sheet_name="시제품정보")
    test = pd.read_excel(xl, sheet_name="안정성테스트결과")
    info["작성일"] = pd.to_datetime(info["작성일"], errors="coerce")
    test["측정일"]  = pd.to_datetime(test["측정일"],  errors="coerce")
    return info, test

info_df, test_df = load_data(uploaded)
merged = test_df.merge(info_df, on="시제품코드", how="left")

# ── 색상 팔레트 ──────────────────────────────────────────────────────────────
PASS_COLORS = {"적합": "#2ecc71", "경미변화": "#f39c12", "불적합": "#e74c3c"}
GRADE_COLORS = {"출시 가능": "#27ae60", "추가 검토 필요": "#e67e22", "출시 불가": "#c0392b"}

# ════════════════════════════════════════════════════════════════════════════
# 이상 탐지 & 종합 점수 계산 함수
# ════════════════════════════════════════════════════════════════════════════
PH_LOW, PH_HIGH = 4.5, 7.0   # 화장품 일반 기준

def compute_scores(test_df, info_df):
    records = []
    for code, grp in test_df.groupby("시제품코드"):
        n = len(grp)

        # ① 판정결과 점수 (40점) — 적합 100%, 경미변화 50% 인정
        pass_r  = (grp["판정결과"] == "적합").mean()
        minor_r = (grp["판정결과"] == "경미변화").mean()
        score_result = (pass_r * 1.0 + minor_r * 0.5) * 40

        # ② pH 안정성 (20점) — 범위 이탈 + 변동성 패널티
        ph_in  = ((grp["pH"] >= PH_LOW) & (grp["pH"] <= PH_HIGH)).mean()
        ph_cv  = grp["pH"].std() / grp["pH"].mean() if grp["pH"].mean() else 1
        score_ph = ph_in * 20 * max(0, 1 - ph_cv * 5)

        # ③ 점도 안정성 (20점) — 변동계수(CV)가 낮을수록 안정적
        vis_cv = grp["점도_cP"].std() / grp["점도_cP"].mean() if grp["점도_cP"].mean() else 1
        score_vis = max(0, 1 - vis_cv * 3) * 20

        # ④ 외관 안정성 (20점) — 색상·향·분리 3항목 평균
        color_ok = (grp["색상변화등급"] <= 1).mean()
        scent_ok = (grp["향변화여부"] == "N").mean()
        sep_ok   = (grp["분리현상여부"] == "N").mean()
        score_app = ((color_ok + scent_ok + sep_ok) / 3) * 20

        total = score_result + score_ph + score_vis + score_app

        # 이상 플래그 (각 항목별 경고 여부)
        flag_result = pass_r < 0.5
        flag_ph     = ph_in < 0.8 or ph_cv > 0.05
        flag_vis    = vis_cv > 0.15
        flag_app    = (color_ok + scent_ok + sep_ok) / 3 < 0.7

        # 출시 등급
        if total >= 72:
            grade = "출시 가능"
        elif total >= 50:
            grade = "추가 검토 필요"
        else:
            grade = "출시 불가"

        info_row = info_df[info_df["시제품코드"] == code].iloc[0] if len(info_df[info_df["시제품코드"] == code]) else {}

        records.append({
            "시제품코드":     code,
            "제품유형":       info_row.get("제품유형", "-"),
            "제형":           info_row.get("제형", "-"),
            "개발단계":       info_row.get("개발단계", "-"),
            "주요컨셉":       info_row.get("주요컨셉", "-"),
            "담당팀":         info_row.get("담당팀", "-"),
            "테스트건수":     n,
            "적합률(%)":      round(pass_r * 100, 1),
            "경미변화율(%)":  round(minor_r * 100, 1),
            "평균pH":         round(grp["pH"].mean(), 2),
            "pH_CV":          round(ph_cv * 100, 1),
            "점도CV(%)":      round(vis_cv * 100, 1),
            "색상변화평균":   round(grp["색상변화등급"].mean(), 2),
            "향변화발생률(%)": round((grp["향변화여부"] == "Y").mean() * 100, 1),
            "분리현상발생률(%)": round((grp["분리현상여부"] == "Y").mean() * 100, 1),
            "판정결과점수":   round(score_result, 1),
            "pH안정성점수":   round(score_ph, 1),
            "점도안정성점수": round(score_vis, 1),
            "외관안정성점수": round(score_app, 1),
            "종합점수":       round(total, 1),
            "출시등급":       grade,
            "⚠판정이상":     flag_result,
            "⚠pH이상":       flag_ph,
            "⚠점도이상":     flag_vis,
            "⚠외관이상":     flag_app,
        })
    return pd.DataFrame(records)

score_df = compute_scores(test_df, info_df)

# ── KPI 카드 ─────────────────────────────────────────────────────────────────
st.markdown("## 📊 핵심 지표")
k1, k2, k3, k4, k5, k6 = st.columns(6)
k1.metric("총 시제품 수",     f"{info_df['시제품코드'].nunique()}개")
k2.metric("총 테스트 건수",   f"{len(test_df)}건")
k3.metric("출시 가능",        f"{(score_df['출시등급']=='출시 가능').sum()}개")
k4.metric("추가 검토 필요",   f"{(score_df['출시등급']=='추가 검토 필요').sum()}개")
k5.metric("출시 불가",        f"{(score_df['출시등급']=='출시 불가').sum()}개")
k6.metric("전체 적합률",      f"{(test_df['판정결과']=='적합').mean()*100:.1f}%")

st.divider()

# ── 탭 구성 ──────────────────────────────────────────────────────────────────
tab1, tab2, tab3, tab4 = st.tabs([
    "🏭 시제품 현황",
    "🔬 안정성 테스트 분석",
    "🚨 이상 탐지 & 출시 가능성",
    "🔍 상세 데이터 조회",
])

# ════════════════════════════════════════════════════════════════════════════
# TAB 1: 시제품 현황
# ════════════════════════════════════════════════════════════════════════════
with tab1:
    c1, c2, c3 = st.columns(3)
    with c1:
        fig = px.pie(info_df, names="제품유형", title="제품유형별 분포",
                     hole=0.4, color_discrete_sequence=px.colors.qualitative.Pastel)
        fig.update_traces(textposition="inside", textinfo="percent+label")
        fig.update_layout(showlegend=False, margin=dict(t=40, b=10))
        st.plotly_chart(fig, use_container_width=True)

    with c2:
        stage_order = ["초기", "중간", "최종검토"]
        sc = info_df["개발단계"].value_counts().reindex(stage_order, fill_value=0).reset_index()
        sc.columns = ["개발단계", "건수"]
        fig = px.bar(sc, x="개발단계", y="건수", title="개발단계별 시제품 수",
                     color="개발단계", color_discrete_sequence=["#74b9ff","#0984e3","#2d3436"], text="건수")
        fig.update_traces(textposition="outside")
        fig.update_layout(showlegend=False, margin=dict(t=40, b=10))
        st.plotly_chart(fig, use_container_width=True)

    with c3:
        tc = info_df["담당팀"].value_counts().reset_index()
        tc.columns = ["담당팀", "건수"]
        fig = px.bar(tc, x="건수", y="담당팀", orientation="h", title="담당팀별 시제품 수",
                     color="건수", color_continuous_scale="Blues", text="건수")
        fig.update_traces(textposition="outside")
        fig.update_layout(showlegend=False, coloraxis_showscale=False, margin=dict(t=40, b=10))
        st.plotly_chart(fig, use_container_width=True)

    st.markdown("### 시제품 정보 테이블")
    st.dataframe(info_df, use_container_width=True, hide_index=True)

# ════════════════════════════════════════════════════════════════════════════
# TAB 2: 안정성 테스트 분석
# ════════════════════════════════════════════════════════════════════════════
with tab2:
    c4, c5 = st.columns(2)
    with c4:
        rc = test_df["판정결과"].value_counts().reset_index()
        rc.columns = ["판정결과", "건수"]
        fig = px.pie(rc, names="판정결과", values="건수", title="전체 판정결과 분포",
                     hole=0.45, color="판정결과", color_discrete_map=PASS_COLORS)
        fig.update_traces(textposition="inside", textinfo="percent+label")
        fig.update_layout(margin=dict(t=40, b=10))
        st.plotly_chart(fig, use_container_width=True)

    with c5:
        cr = test_df.groupby(["테스트조건","판정결과"]).size().reset_index(name="건수")
        fig = px.bar(cr, x="테스트조건", y="건수", color="판정결과",
                     title="테스트조건별 판정결과", color_discrete_map=PASS_COLORS,
                     barmode="stack", text="건수")
        fig.update_traces(textposition="inside")
        fig.update_layout(margin=dict(t=40, b=10))
        st.plotly_chart(fig, use_container_width=True)

    st.markdown("### 시제품 × 테스트조건 판정결과 히트맵")
    pivot = test_df.pivot_table(index="시제품코드", columns="테스트조건",
                                values="판정결과",
                                aggfunc=lambda x: x.mode()[0] if len(x) > 0 else "-")
    result_map = {"적합": 2, "경미변화": 1, "불적합": 0}
    pivot_num = pivot.applymap(lambda v: result_map.get(v, -1))
    fig = go.Figure(go.Heatmap(
        z=pivot_num.values, x=pivot_num.columns.tolist(), y=pivot_num.index.tolist(),
        text=pivot.values, texttemplate="%{text}",
        colorscale=[[0,"#e74c3c"],[0.5,"#f39c12"],[1,"#2ecc71"]],
        zmin=0, zmax=2, showscale=False,
    ))
    fig.update_layout(title="시제품별 테스트조건 판정결과",
                      xaxis_title="테스트조건", yaxis_title="시제품코드",
                      margin=dict(t=40,b=40), height=380)
    st.plotly_chart(fig, use_container_width=True)

    c6, c7 = st.columns(2)
    with c6:
        fig = px.box(merged, x="시제품코드", y="점도_cP", color="테스트조건",
                     title="시제품별 점도(cP) 분포", points="all")
        fig.update_layout(margin=dict(t=40,b=10))
        st.plotly_chart(fig, use_container_width=True)

    with c7:
        fig = px.scatter(merged, x="보관기간_주", y="pH", color="판정결과",
                         symbol="테스트조건", hover_data=["시제품코드","보관온도"],
                         title="보관기간에 따른 pH 변화", color_discrete_map=PASS_COLORS)
        # pH 기준선 표시
        fig.add_hrect(y0=PH_LOW, y1=PH_HIGH, fillcolor="green", opacity=0.05,
                      line_width=1, line_color="green",
                      annotation_text="정상 범위(4.5~7.0)", annotation_position="top left")
        fig.update_layout(margin=dict(t=40,b=10))
        st.plotly_chart(fig, use_container_width=True)

# ════════════════════════════════════════════════════════════════════════════
# TAB 3: 이상 탐지 & 출시 가능성
# ════════════════════════════════════════════════════════════════════════════
with tab3:

    # ── 3-1. 이상 탐지 매트릭스 ──────────────────────────────────────────────
    st.markdown("### 🚨 시제품별 이상 탐지 매트릭스")
    st.caption("각 항목에서 이상이 탐지된 경우 🔴, 정상은 🟢로 표시됩니다.")

    flag_cols = ["⚠판정이상", "⚠pH이상", "⚠점도이상", "⚠외관이상"]
    label_map = {"⚠판정이상": "판정결과", "⚠pH이상": "pH 안정성",
                 "⚠점도이상": "점도 안정성", "⚠외관이상": "외관 안정성"}

    flag_data = score_df[["시제품코드"] + flag_cols].copy()
    for col in flag_cols:
        flag_data[col] = flag_data[col].map({True: "🔴 이상", False: "🟢 정상"})
    flag_data.columns = ["시제품코드"] + [label_map[c] for c in flag_cols]

    # 전체 이상 건수 계산
    anomaly_count = score_df[flag_cols].sum(axis=1)
    flag_data["이상 항목 수"] = anomaly_count.values

    st.dataframe(flag_data.set_index("시제품코드"), use_container_width=True)

    st.divider()

    # ── 3-2. 종합 점수 & 출시 등급 ───────────────────────────────────────────
    st.markdown("### 📊 시제품별 종합 출시 가능성 점수")

    score_sorted = score_df.sort_values("종합점수", ascending=True)
    bar_colors = [GRADE_COLORS[g] for g in score_sorted["출시등급"]]

    fig = go.Figure()
    fig.add_trace(go.Bar(
        y=score_sorted["시제품코드"],
        x=score_sorted["종합점수"],
        orientation="h",
        marker_color=bar_colors,
        text=[f"{s}점  [{g}]" for s, g in zip(score_sorted["종합점수"], score_sorted["출시등급"])],
        textposition="outside",
        hovertemplate=(
            "<b>%{y}</b><br>"
            "종합점수: %{x}점<br>"
            "<extra></extra>"
        ),
    ))
    fig.add_vline(x=72, line_dash="dash", line_color="#27ae60",
                  annotation_text="출시 가능 기준(72점)", annotation_position="top right")
    fig.add_vline(x=50, line_dash="dash", line_color="#e67e22",
                  annotation_text="추가검토 기준(50점)", annotation_position="bottom right")
    fig.update_layout(
        title="시제품별 종합 점수 (만점 100점)",
        xaxis=dict(range=[0, 115], title="종합 점수"),
        yaxis_title="시제품코드",
        height=420,
        margin=dict(t=50, b=30, r=20),
    )
    st.plotly_chart(fig, use_container_width=True)

    # ── 3-3. 레이더 차트 (다차원 안정성 비교) ──────────────────────────────────
    st.markdown("### 🕸 시제품별 안정성 프로파일 비교 (레이더 차트)")

    radar_metrics  = ["판정결과점수", "pH안정성점수", "점도안정성점수", "외관안정성점수"]
    radar_max      = [40, 20, 20, 20]  # 각 항목 만점
    radar_labels   = ["판정결과\n(40점)", "pH 안정성\n(20점)", "점도 안정성\n(20점)", "외관 안정성\n(20점)"]

    sel_products = st.multiselect(
        "레이더 차트에 표시할 시제품을 선택하세요",
        options=score_df["시제품코드"].tolist(),
        default=score_df["시제품코드"].tolist()[:5],
    )

    radar_fig = go.Figure()
    colors = px.colors.qualitative.Plotly
    for i, code in enumerate(sel_products):
        row = score_df[score_df["시제품코드"] == code].iloc[0]
        values_pct = [row[m] / mx * 100 for m, mx in zip(radar_metrics, radar_max)]
        values_pct += values_pct[:1]  # 닫기
        labels_loop = radar_labels + radar_labels[:1]
        radar_fig.add_trace(go.Scatterpolar(
            r=values_pct,
            theta=radar_labels + radar_labels[:1],
            fill="toself",
            name=f"{code} ({row['출시등급']})",
            line_color=colors[i % len(colors)],
            opacity=0.65,
        ))
    radar_fig.update_layout(
        polar=dict(radialaxis=dict(visible=True, range=[0, 100])),
        showlegend=True,
        height=480,
        margin=dict(t=30, b=30),
    )
    st.plotly_chart(radar_fig, use_container_width=True)

    st.divider()

    # ── 3-4. 시제품별 인사이트 카드 ──────────────────────────────────────────
    st.markdown("### 📋 시제품별 종합 인사이트 카드")

    for _, row in score_df.iterrows():
        grade  = row["출시등급"]
        icon   = {"출시 가능": "✅", "추가 검토 필요": "⚠️", "출시 불가": "❌"}[grade]
        color  = GRADE_COLORS[grade]

        with st.expander(f"{icon} {row['시제품코드']}  |  {row['제품유형']} · {row['제형']}  |  종합 {row['종합점수']}점  →  **{grade}**"):
            ci1, ci2, ci3 = st.columns(3)

            ci1.markdown("**기본 정보**")
            ci1.markdown(f"- 개발단계: `{row['개발단계']}`")
            ci1.markdown(f"- 주요컨셉: `{row['주요컨셉']}`")
            ci1.markdown(f"- 담당팀: `{row['담당팀']}`")
            ci1.markdown(f"- 테스트건수: `{row['테스트건수']}건`")

            ci2.markdown("**물성 요약**")
            ci2.markdown(f"- 평균 pH: `{row['평균pH']}`  ({'⚠️ 주의' if row['⚠pH이상'] else '✅ 정상'})")
            ci2.markdown(f"- 점도 변동(CV): `{row['점도CV(%)']}%`  ({'⚠️ 주의' if row['⚠점도이상'] else '✅ 정상'})")
            ci2.markdown(f"- 색상변화 평균: `{row['색상변화평균']}`")
            ci2.markdown(f"- 향변화 발생률: `{row['향변화발생률(%)']}%`")
            ci2.markdown(f"- 분리현상 발생률: `{row['분리현상발생률(%)']}%`")

            ci3.markdown("**점수 세부 내역**")
            ci3.markdown(f"- 판정결과 점수: `{row['판정결과점수']} / 40`  ({'⚠️' if row['⚠판정이상'] else '✅'})")
            ci3.markdown(f"- pH 안정성: `{row['pH안정성점수']} / 20`  ({'⚠️' if row['⚠pH이상'] else '✅'})")
            ci3.markdown(f"- 점도 안정성: `{row['점도안정성점수']} / 20`  ({'⚠️' if row['⚠점도이상'] else '✅'})")
            ci3.markdown(f"- 외관 안정성: `{row['외관안정성점수']} / 20`  ({'⚠️' if row['⚠외관이상'] else '✅'})")
            ci3.markdown(f"**→ 종합: `{row['종합점수']}점`**")

            # 이상 항목 기반 권고 메시지
            issues = []
            if row["⚠판정이상"]:
                issues.append(f"판정결과 적합률이 {row['적합률(%)']}%로 낮음 — 처방 재검토 필요")
            if row["⚠pH이상"]:
                issues.append(f"pH 변동 또는 범위 이탈 감지 (평균 {row['평균pH']}) — 완충제 조정 검토")
            if row["⚠점도이상"]:
                issues.append(f"점도 변동계수 {row['점도CV(%)']}%로 불안정 — 유화 안정성 재확인 필요")
            if row["⚠외관이상"]:
                issues.append(f"외관 안정성 이상 (색상변화 {row['색상변화평균']}, 향변화 {row['향변화발생률(%)']}%) — 보존제·향료 계통 점검")

            if issues:
                st.markdown("**🔍 개선 권고사항**")
                for iss in issues:
                    st.warning(iss)
            else:
                st.success("모든 항목 이상 없음 — 출시 조건 충족")

    st.divider()

    # ── 3-5. 출시 가능성 요약 테이블 ─────────────────────────────────────────
    st.markdown("### 📊 출시 가능성 요약 테이블")
    display_cols = ["시제품코드", "제품유형", "제형", "개발단계", "담당팀",
                    "적합률(%)", "평균pH", "점도CV(%)", "색상변화평균",
                    "판정결과점수", "pH안정성점수", "점도안정성점수", "외관안정성점수",
                    "종합점수", "출시등급"]

    def grade_style(val):
        color = GRADE_COLORS.get(val, "")
        if color:
            return f"background-color: {color}33; color: {color}; font-weight: bold"
        return ""

    styled = score_df[display_cols].style.applymap(grade_style, subset=["출시등급"])
    st.dataframe(styled, use_container_width=True, hide_index=True)

# ════════════════════════════════════════════════════════════════════════════
# TAB 4: 상세 데이터 조회
# ════════════════════════════════════════════════════════════════════════════
with tab4:
    st.markdown("### 🔍 안정성 테스트 데이터 필터링 조회")
    col_f1, col_f2, col_f3 = st.columns(3)
    with col_f1:
        sel_product = st.multiselect("시제품코드", options=sorted(test_df["시제품코드"].unique()),
                                     default=sorted(test_df["시제품코드"].unique()))
    with col_f2:
        sel_cond = st.multiselect("테스트조건", options=test_df["테스트조건"].unique().tolist(),
                                  default=test_df["테스트조건"].unique().tolist())
    with col_f3:
        sel_result = st.multiselect("판정결과", options=test_df["판정결과"].unique().tolist(),
                                    default=test_df["판정결과"].unique().tolist())

    filtered = test_df[
        test_df["시제품코드"].isin(sel_product) &
        test_df["테스트조건"].isin(sel_cond) &
        test_df["판정결과"].isin(sel_result)
    ]

    st.dataframe(
        filtered.style.applymap(
            lambda v: f"background-color: {PASS_COLORS.get(v,'')}22; color: {PASS_COLORS.get(v,'black')}; font-weight: bold;"
            if v in PASS_COLORS else "",
            subset=["판정결과"],
        ),
        use_container_width=True,
        height=450,
    )
    st.caption(f"총 {len(filtered)}건 표시 중")
