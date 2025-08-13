import streamlit as st
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

@st.cache_data
def carica_dati():
    fonti = ['Geothermal', 'Hydro', 'Photovoltaic', 'Wind']
    tabella = pd.read_excel('tabella_richiesta.xlsx')
    tabella['anno'] = tabella['data'].astype(str).str[:4]
    df_mgp = pd.read_excel('medie orarie mgp.xlsx', sheet_name='totali')
    df_mgp['anno'] = df_mgp['anno'].astype(str)
    tabella_mgp = df_mgp.pivot_table(index='anno', columns='Fonte', values='MWh medi', aggfunc='first')
    tabella_mgp = tabella_mgp.reindex(columns=fonti)
    tabella_mgp = tabella_mgp.round(2)
    risultati = {}
    for fonte in fonti:
        if fonte in tabella.columns:
            media_oraria = tabella.groupby('anno')[fonte].mean().round(2)
            risultati[fonte] = media_oraria
    df_media = pd.DataFrame(risultati)
    df_media.index.name = 'Anno'
    percentuali_mgp = tabella_mgp / df_media
    percentuali_mgp = percentuali_mgp.clip(upper=1).round(3)
    return fonti, tabella, df_media, percentuali_mgp

def main():
    st.title('Analisi rendite inframarginali fonti rinnovabili in MGP dal 2020 al 2025')

    # --- Visualizzazione PDF esplicativo ---
    import base64
    st.header('Documento esplicativo PDF')
    pdf_path = 'Procedura_di_Calcolo_delle_Rendite_Inframarginali.pdf'
    mostra_pdf = st.checkbox('Visualizza il documento esplicativo PDF', value=False)
    try:
        with open(pdf_path, 'rb') as f:
            base64_pdf = base64.b64encode(f.read()).decode('utf-8')
        if mostra_pdf:
            pdf_display = f'<iframe src="data:application/pdf;base64,{base64_pdf}" width="700" height="900" type="application/pdf"></iframe>'
            st.markdown(pdf_display, unsafe_allow_html=True)
        with open(pdf_path, 'rb') as f:
            st.download_button('Scarica il PDF esplicativo', f, file_name='Procedura_di_Calcolo_delle_Rendite_Inframarginali.pdf')
    except FileNotFoundError:
        st.warning('PDF esplicativo non trovato. Assicurati che il file Procedura_di_Calcolo_delle_Rendite_Inframarginali.pdf sia presente nella cartella del progetto.')
    try:
        fonti, tabella, df_media, percentuali_mgp = carica_dati()
    except Exception as e:
        st.error(f"Errore nel caricamento dei dati: {e}")
        return

    st.header("Parametri di calcolo rendite inframarginali")

    costi_variabili = {}
    param_widgets = {}
    st.markdown(":information_source: **Il costo variabile da inserire è inteso come SRMC (Short-Run Marginal Cost - €/MWh)**")
    col1, col2, col3, col4 = st.columns(4)
    for i, fonte in enumerate(fonti):
        with [col1, col2, col3, col4][i]:
            costi_variabili[fonte] = st.number_input(f"Costo variabile (SMRC) €/MWh {fonte}", min_value=0.0, value=5.0, step=1.0)

    st.markdown("**Seleziona cap o strike CFD per anno, tecnologia e mesi di applicazione (€/MWh)**")
    anni_possibili = sorted(tabella['anno'].unique())
    mesi_base = ['01','02','03','04','05','06','07','08','09','10','11','12']
    mesi_possibili = ['tutti'] + mesi_base
    for anno in anni_possibili:
        for fonte in fonti:
            key = (anno, fonte)
            tipo = st.selectbox(f"Tipo ({fonte} {anno})", options=["nessuno", "cap", "strike CFD"], key=f"tipo_{fonte}_{anno}")
            valore_disabled = tipo == "nessuno"
            mesi_disabled = tipo == "nessuno"
            valore = st.number_input(f"Valore ({fonte} {anno})", min_value=0.0, value=0.0, step=1.0, key=f"valore_{fonte}_{anno}", disabled=valore_disabled)
            mesi = st.multiselect(f"Mesi ({fonte} {anno})", options=mesi_possibili, key=f"mesi_{fonte}_{anno}", disabled=mesi_disabled)
            if 'tutti' in mesi:
                mesi = mesi_base
            param_widgets[key] = {'tipo': tipo, 'valore': valore, 'mesi': mesi}

    if st.button("Calcola rendita inframarginale"):
        tab = tabella.copy()
        tab['anno'] = tab['data'].astype(str).str[:4]
        tab['mese'] = tab['data'].astype(str).str[4:6]
        tab['cluster_tecno_marginale'] = tab['cluster_tecno_marginale'].astype(str).str.strip().str.upper()
        mask = tab['cluster_tecno_marginale'] == 'TERMOELETTRICO'
        tab = tab[mask]
        rendite = []
        for fonte in fonti:
            energia_fonte = tab[fonte] if fonte in tab.columns else 0
            anno_col = tab['anno']
            mese_col = tab['mese']
            try:
                perc_mgp = [percentuali_mgp.loc[a, fonte] if a in percentuali_mgp.index and fonte in percentuali_mgp.columns else 0 for a in anno_col]
            except Exception as e:
                st.error('Tabella percentuali_mgp non trovata: assicurati di aver eseguito la cella di calcolo delle percentuali!')
                return
            energia_mgp = energia_fonte * perc_mgp
            prezzo_zonale = tab['media prezzi zonali']
            costo_var = costi_variabili[fonte]
            delta = []
            for idx, (p, a, m) in enumerate(zip(prezzo_zonale, anno_col, mese_col)):
                param = param_widgets.get((a, fonte), None)
                if param and m in param['mesi']:
                    if param['tipo'] == 'cap':
                        val = param['valore']
                        d = (min(p, val) if p is not None and val is not None and p > val else p) - costo_var if p is not None else 0
                    elif param['tipo'] == 'strike CFD':
                        val = param['valore']
                        d = (val - costo_var) if val is not None else 0
                    else:
                        d = (p - costo_var) if p is not None else 0
                else:
                    d = (p - costo_var) if p is not None else 0
                delta.append(d)
            rendita = energia_mgp * delta
            rendite.append(pd.DataFrame({
                'data': tab['data'],
                'ora': tab['ora'],
                'anno': anno_col,
                'mese': mese_col,
                'fonte': fonte,
                'rendita': rendita
            }))
        df_rendita = pd.concat(rendite, ignore_index=True)
        df_rendita['data'] = df_rendita['data'].astype(str)
        df_rendita['rendita'] = (df_rendita['rendita'] / 1_000).round(2)
        agg_df = df_rendita.groupby(['anno', 'fonte'])['rendita'].sum().reset_index()
        agg_df['anno'] = agg_df['anno'].astype(str)
        agg_df = agg_df.sort_values('anno')
        agg_df['rendita_mln'] = (agg_df['rendita'] / 1_000).round(3)
        pivot = agg_df.pivot(index='anno', columns='fonte', values='rendita_mln').fillna(0)
        x = pivot.index.astype(str)
        y = [pivot[f].values for f in pivot.columns]
        fig, ax = plt.subplots(figsize=(12,6))
        ax.stackplot(x, *y, labels=pivot.columns)
        ax.set_xlabel('Anno')
        ax.set_ylabel('Rendita inframarginale [milioni di €]')
        ax.set_title('Rendite inframarginali cumulate per fonte rinnovabile e anno')
        ax.legend(loc='upper left')
        st.pyplot(fig)
        tabella_rendite = pivot.copy()
        tabella_rendite['Totale'] = tabella_rendite.sum(axis=1)
        st.subheader("Tabella rendite per anno e fonte (milioni di euro)")
        st.dataframe(tabella_rendite.round(3).reset_index())

if __name__ == '__main__':
    main()
