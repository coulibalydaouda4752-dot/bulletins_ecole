import io
from datetime import datetime
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

MOIS_MENSUALITES = [
    "Octobre", "Novembre", "Décembre", "Janvier", "Février",
    "Mars", "Avril", "Mai", "Juin"
]
MENSUALITE_FCFA = 15000
TOTAL_ANNUEL_FCFA = MENSUALITE_FCFA * len(MOIS_MENSUALITES)


def formater_fcfa(montant: float) -> str:
    return f"{float(montant):,.0f}".replace(",", " ") + " FCFA"


def _injecter_css_compta():
    st.markdown(
        """
        <style>
        .compta-grille button {
            padding: 0.45rem 0.25rem !important;
            font-size: 0.82rem !important;
            white-space: nowrap !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _prochain_numero_recu(supabase, annee_courante: int) -> str:
    prefixe = f"REC-{annee_courante}-"
    try:
        res = (
            supabase.table("paiements")
            .select("numero_recu")
            .like("numero_recu", f"{prefixe}%")
            .execute()
        )
        max_seq = 0
        for row in (res.data or []):
            num = str(row.get("numero_recu") or "")
            if num.startswith(prefixe):
                try:
                    max_seq = max(max_seq, int(num.split("-")[-1]))
                except ValueError:
                    pass
        return f"{prefixe}{max_seq + 1:04d}"
    except Exception:
        return f"{prefixe}{datetime.now().strftime('%H%M%S')}"


def generer_recu_pdf(
    paiement: dict,
    total_cumule: float,
    reste: float,
    couleur_marine: str,
    couleur_or: str,
) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, rightMargin=32, leftMargin=32, topMargin=28, bottomMargin=32
    )
    styles = getSampleStyleSheet()
    story = []

    s_titre = ParagraphStyle(
        "Titre", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=12, textColor=colors.HexColor(couleur_marine)
    )
    s_d = ParagraphStyle(
        "Droite", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=10, alignment=TA_RIGHT, textColor=colors.HexColor(couleur_marine)
    )
    s_l = ParagraphStyle("Gauche", parent=styles["Normal"], fontName="Helvetica", fontSize=9.5)
    s_r = ParagraphStyle(
        "DroiteVal", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=9.5, alignment=TA_RIGHT
    )

    entete = Table(
        [[
            Paragraph(
                "École Privée Diaratigui COULIBALY<br/><font size=8.5 color='#5B5B5B'>CAP Kalaban-Coro</font>",
                s_titre,
            ),
            Paragraph(
                f"REÇU<br/><font size=9 color='#5B5B5B'>N° {paiement['numero_recu']}</font>",
                s_d,
            ),
        ]],
        colWidths=[340, 190],
    )
    entete.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, -1), 1.5, colors.HexColor(couleur_marine)),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(entete)
    story.append(Spacer(1, 10))
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor(couleur_or)))
    story.append(Spacer(1, 12))

    tableau = Table(
        [
            ["Élève", f"{paiement['nom']} {paiement['prenom']}"],
            ["Classe", paiement["classe"]],
            ["Objet", f"Mensualité de {paiement['mois']}"],
            ["Mode", paiement["mode_paiement"]],
            ["Date", paiement["date_paiement"]],
            ["Montant reçu", formater_fcfa(paiement["montant"])],
            ["Total versé", formater_fcfa(total_cumule)],
            ["Reste indicatif", formater_fcfa(reste)],
        ],
        colWidths=[170, 360],
    )
    tableau.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#94A3B8")),
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F2EFE6")),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("PADDING", (0, 0), (-1, -1), 7),
    ]))
    story.append(tableau)
    story.append(Spacer(1, 24))
    story.append(
        Table(
            [[Paragraph("Le parent / l'élève", s_l), Paragraph("La comptabilité (cachet)", s_r)]],
            colWidths=[265, 265],
        )
    )

    doc.build(story)
    buffer.seek(0)
    return buffer.getvalue()


def _construire_situation_classe(df_classe: pd.DataFrame, paiements_annee: list, mois_reference: str) -> pd.DataFrame:
    lignes = []
    for _, r in df_classe.iterrows():
        eid = str(r["id"])
        p_eleve = [p for p in paiements_annee if str(p.get("eleve_id")) == eid]
        mois_payes = sorted(
            {p.get("mois") for p in p_eleve if p.get("mois")},
            key=lambda m: MOIS_MENSUALITES.index(m) if m in MOIS_MENSUALITES else 99,
        )
        total_verse = sum(float(p.get("montant") or 0) for p in p_eleve)
        reste = max(0.0, TOTAL_ANNUEL_FCFA - total_verse)

        if mois_reference == "Année complète":
            a_jour_mois = len(mois_payes) == len(MOIS_MENSUALITES)
        else:
            a_jour_mois = mois_reference in mois_payes

        if len(mois_payes) == 0:
            statut = "Impayé (0 mois)"
        elif len(mois_payes) == len(MOIS_MENSUALITES):
            statut = "Soldé"
        else:
            statut = "Partiel"

        lignes.append({
            "id": eid,
            "Nom": r["nom"],
            "Prénom": r["prenom"],
            "Classe": r["classe"],
            "Mois réglés": f"{len(mois_payes)}/{len(MOIS_MENSUALITES)}",
            "Mois payés": ", ".join(mois_payes) if mois_payes else "—",
            f"Payé ({mois_reference})": "Oui" if a_jour_mois else "Non",
            "Total versé": int(total_verse),
            "Reste à payer": int(reste),
            "Statut": statut,
        })
    return pd.DataFrame(lignes)


def afficher_comptabilite(
    supabase,
    df_eleves: pd.DataFrame,
    classes: list,
    annee_scolaire: str,
    trimestre: str,
    utilisateur: str,
    couleur_marine: str = "#13294B",
    couleur_or: str = "#C89B3C",
):
    _injecter_css_compta()
    st.title("Comptabilité")

    tab_enc, tab_sit, tab_jour = st.tabs([
        "Encaisser une mensualité",
        "Situation par classe",
        "Journal des paiements",
    ])

    try:
        res = (
            supabase.table("paiements")
            .select("*")
            .eq("annee_scolaire", annee_scolaire)
            .order("created_at", desc=True)
            .execute()
        )
        paiements_annee = res.data or []
    except Exception as e:
        st.error(f"Erreur de lecture de `paiements` : {e}")
        paiements_annee = []

    # ------------------------------------------
    # 1. ENCAISSER UNE MENSUALITÉ
    # ------------------------------------------
    with tab_enc:
        recu_actif = st.session_state.get("recu_paiement_actif")
        if recu_actif:
            st.success(
                f"Paiement enregistré — Mensualité de **{recu_actif['mois']}** "
                f"pour **{recu_actif['nom']} {recu_actif['prenom']}** (Reçu **{recu_actif['numero_recu']}**)."
            )
            total_cumule = sum(
                float(p.get("montant") or 0)
                for p in paiements_annee
                if str(p.get("eleve_id")) == str(recu_actif["eleve_id"])
            )
            reste = max(0.0, TOTAL_ANNUEL_FCFA - total_cumule)
            pdf_bytes = generer_recu_pdf(recu_actif, total_cumule, reste, couleur_marine, couleur_or)

            c1, c2, c3 = st.columns(3)
            with c1:
                if st.button("🖨️ Imprimer", use_container_width=True):
                    components.html("<script>window.print();</script>", height=0)
            with c2:
                st.download_button(
                    "📄 Télécharger PDF",
                    data=pdf_bytes,
                    file_name=f"{recu_actif['numero_recu']}.pdf",
                    mime="application/pdf",
                    type="primary",
                    use_container_width=True,
                )
            with c3:
                if st.button("Nouveau paiement", use_container_width=True):
                    st.session_state.pop("recu_paiement_actif", None)
                    st.rerun()
            return

        if df_eleves.empty:
            st.warning("Aucun élève enregistré.")
            return

        col_f1, col_f2 = st.columns([1, 2])
        with col_f1:
            classe_filtre = st.selectbox("Classe", ["Toutes"] + list(classes), key="compta_enc_classe")
        with col_f2:
            recherche = st.text_input(
                "Recherche dynamique (nom ou prénom)",
                placeholder="Tape un nom ou prénom...",
                key="compta_enc_search",
            ).strip().lower()

        df_match = df_eleves.copy()
        if classe_filtre != "Toutes":
            df_match = df_match[df_match["classe"] == classe_filtre]
        if recherche:
            masque = (
                df_match["nom"].astype(str).str.lower().str.contains(recherche, na=False)
                | df_match["prenom"].astype(str).str.lower().str.contains(recherche, na=False)
            )
            df_match = df_match[masque]

        if df_match.empty:
            st.info("Aucun élève ne correspond à ce filtre.")
            return

        # Sélection rapide via liste filtrée
        options = {
            f"{r['nom']} {r['prenom']} — {r['classe']}": r
            for _, r in df_match.iterrows()
        }
        liste_labels = list(options.keys())
        if "compta_enc_selected_label" not in st.session_state or st.session_state["compta_enc_selected_label"] not in options:
            st.session_state["compta_enc_selected_label"] = liste_labels[0]

        choix_label = st.selectbox(
            f"Résultats ({len(liste_labels)}) — cliquer pour sélectionner :",
            liste_labels,
            index=liste_labels.index(st.session_state["compta_enc_selected_label"]),
            key="compta_enc_select",
        )
        st.session_state["compta_enc_selected_label"] = choix_label
        eleve = options[choix_label]
        eleve_id = str(eleve["id"])

        paiements_eleve = [p for p in paiements_annee if str(p.get("eleve_id")) == eleve_id]
        mois_payes = {p.get("mois") for p in paiements_eleve}
        total_verse = sum(float(p.get("montant") or 0) for p in paiements_eleve)
        reste_actuel = max(0.0, TOTAL_ANNUEL_FCFA - total_verse)

        initiales = (str(eleve["nom"])[:1] + str(eleve["prenom"])[:1]).upper()
        st.markdown(
            f"""
            <div class="carte" style="display:flex; justify-content:space-between; align-items:center;">
                <div style="display:flex; align-items:center; gap:0.8rem;">
                    <div style="width:42px; height:42px; border-radius:50%; background:#13294B; color:#F2EFE6 !important; display:flex; align-items:center; justify-content:center; font-weight:700;">{initiales}</div>
                    <div><b>{eleve['nom']} {eleve['prenom']}</b><br/><small>{eleve['classe']} · Mensualité : {formater_fcfa(MENSUALITE_FCFA)}</small></div>
                </div>
                <div style="display:flex; gap:1.5rem;">
                    <div><small>Mois réglés</small><br/><b>{len(mois_payes)}/{len(MOIS_MENSUALITES)}</b></div>
                    <div><small>Total versé</small><br/><b>{int(total_verse):,} F</b></div>
                    <div><small>Reste à payer</small><br/><b>{int(reste_actuel):,} F</b></div>
                </div>
            </div>
            """.replace(",", " "),
            unsafe_allow_html=True,
        )

        mois_non_payes = [m for m in MOIS_MENSUALITES if m not in mois_payes]
        if "compta_mois_sel" not in st.session_state or st.session_state["compta_mois_sel"] in mois_payes:
            st.session_state["compta_mois_sel"] = mois_non_payes[0] if mois_non_payes else "Juin"

        st.markdown("**Mois concerné**")
        st.markdown('<div class="compta-grille">', unsafe_allow_html=True)
        cols_m = st.columns(3)
        for idx_m, m in enumerate(MOIS_MENSUALITES):
            est_paye = m in mois_payes
            est_sel = (st.session_state["compta_mois_sel"] == m) and not est_paye
            tag = "Payé" if est_paye else ("Sélectionné" if est_sel else "À payer")
            with cols_m[idx_m % 3]:
                if st.button(
                    f"{m} ({tag})",
                    key=f"m_{eleve_id}_{m}",
                    disabled=est_paye,
                    use_container_width=True,
                    type="primary" if est_sel else "secondary",
                ):
                    st.session_state["compta_mois_sel"] = m
                    st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)

        mois_cible = st.session_state["compta_mois_sel"]

        with st.form("form_compta_module"):
            c1, c2, c3 = st.columns(3)
            with c1:
                montant_sel = st.number_input("Montant versé (FCFA)", min_value=0, value=MENSUALITE_FCFA, step=500)
            with c2:
                date_sel = st.date_input("Date du paiement", value=datetime.now().date())
            with c3:
                mode_sel = st.selectbox("Mode de paiement", ["Espèces", "Orange Money", "Virement", "Chèque"])

            reste_apres = max(0.0, reste_actuel - float(montant_sel))
            st.caption(f"Reste à payer après ce paiement : **{formater_fcfa(reste_apres)}**")
            valider = st.form_submit_button("Enregistrer le paiement et générer le reçu", type="primary", use_container_width=True)

        if valider:
            if montant_sel <= 0:
                st.error("Le montant doit être supérieur à 0.")
            else:
                payload = {
                    "numero_recu": _prochain_numero_recu(supabase, datetime.now().year),
                    "eleve_id": eleve_id,
                    "nom": eleve["nom"],
                    "prenom": eleve["prenom"],
                    "classe": eleve["classe"],
                    "annee_scolaire": annee_scolaire,
                    "trimestre": trimestre,
                    "mois": mois_cible,
                    "montant": float(montant_sel),
                    "mode_paiement": mode_sel,
                    "date_paiement": str(date_sel),
                    "caissier": utilisateur,
                }
                try:
                    supabase.table("paiements").insert(payload).execute()
                    st.session_state["recu_paiement_actif"] = payload
                    st.rerun()
                except Exception as e:
                    st.error(f"Erreur lors de l'enregistrement : {e}")

    # ------------------------------------------
    # 2. SITUATION PAR CLASSE & FILTRE IMPAYÉS
    # ------------------------------------------
    with tab_sit:
        if df_eleves.empty:
            st.info("Aucun élève enregistré.")
        else:
            cs1, cs2, cs3 = st.columns(3)
            with cs1:
                classe_sit = st.selectbox("Classe à analyser", list(classes), key="sit_classe")
            with cs2:
                mois_ref = st.selectbox("Mois de référence", ["Année complète"] + MOIS_MENSUALITES, key="sit_mois")
            with cs3:
                filtre_statut = st.selectbox(
                    "Filtrer les élèves",
                    ["Tous", "N'ont pas payé (mois/année)", "Impayés (0 mois)", "Partiels", "Soldés"],
                    key="sit_statut",
                )

            df_c = df_eleves[df_eleves["classe"] == classe_sit]
            if df_c.empty:
                st.info(f"Aucun élève dans {classe_sit}.")
            else:
                df_sit = _construire_situation_classe(df_c, paiements_annee, mois_ref)
                col_paye = f"Payé ({mois_ref})"

                if filtre_statut == "N'ont pas payé (mois/année)":
                    df_aff = df_sit[df_sit[col_paye] == "Non"]
                elif filtre_statut == "Impayés (0 mois)":
                    df_aff = df_sit[df_sit["Statut"] == "Impayé (0 mois)"]
                elif filtre_statut == "Partiels":
                    df_aff = df_sit[df_sit["Statut"] == "Partiel"]
                elif filtre_statut == "Soldés":
                    df_aff = df_sit[df_sit["Statut"] == "Soldé"]
                else:
                    df_aff = df_sit

                eff = len(df_sit)
                nb_impayes_ref = int((df_sit[col_paye] == "Non").sum())
                enc_classe = int(df_sit["Total versé"].sum())
                reste_classe = int(df_sit["Reste à payer"].sum())

                k1, k2, k3, k4 = st.columns(4)
                k1.metric("Effectif", eff)
                k2.metric(f"Non réglés ({mois_ref})", nb_impayes_ref)
                k3.metric("Encaissé", f"{enc_classe:,} F".replace(",", " "))
                k4.metric("Reste global", f"{reste_classe:,} F".replace(",", " "))

                st.dataframe(
                    df_aff.drop(columns=["id"]),
                    use_container_width=True,
                    hide_index=True,
                )
                st.download_button(
                    "Exporter la liste filtrée (CSV)",
                    data=df_aff.drop(columns=["id"]).to_csv(index=False).encode("utf-8"),
                    file_name=f"situation_{classe_sit.replace(' ', '_')}_{mois_ref.replace(' ', '_')}.csv",
                    mime="text/csv",
                )

    # ------------------------------------------
    # 3. JOURNAL DES PAIEMENTS
    # ------------------------------------------
    with tab_jour:
        if not paiements_annee:
            st.info("Aucun paiement enregistré pour cette année scolaire.")
        else:
            df_j = pd.DataFrame(paiements_annee)
            cj1, cj2 = st.columns([1, 2])
            with cj1:
                classe_j = st.selectbox("Filtrer par classe", ["Toutes"] + list(classes), key="jour_classe")
            with cj2:
                rech_j = st.text_input("Filtrer par nom / N° reçu", key="jour_search").strip().lower()

            if classe_j != "Toutes":
                df_j = df_j[df_j["classe"] == classe_j]
            if rech_j:
                df_j = df_j[
                    df_j["nom"].astype(str).str.lower().str.contains(rech_j, na=False)
                    | df_j["prenom"].astype(str).str.lower().str.contains(rech_j, na=False)
                    | df_j["numero_recu"].astype(str).str.lower().str.contains(rech_j, na=False)
                ]

            cols_j = [c for c in ["date_paiement", "numero_recu", "nom", "prenom", "classe", "mois", "montant", "mode_paiement"] if c in df_j.columns]
            st.dataframe(df_j[cols_j], use_container_width=True, hide_index=True)
            st.download_button(
                "Exporter le journal (CSV)",
                data=df_j[cols_j].to_csv(index=False).encode("utf-8"),
                file_name=f"journal_paiements_{annee_scolaire}.csv",
                mime="text/csv",
            )
