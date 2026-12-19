import io
from datetime import datetime
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.enums import TA_RIGHT
from reportlab.platypus import HRFlowable, Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

MOIS_MENSUALITES = [
    "Octobre", "Novembre", "Décembre", "Janvier", "Février",
    "Mars", "Avril", "Mai", "Juin"
]
MENSUALITE_FCFA = 15000
TOTAL_ANNUEL_FCFA = MENSUALITE_FCFA * len(MOIS_MENSUALITES)


def formater_fcfa(montant: float) -> str:
    return f"{float(montant):,.0f}".replace(",", " ") + " FCFA"


def generer_recu_pdf(paiement: dict, total_cumule: float, reste: float, couleur_marine: str, couleur_or: str, logo_path: str = "logo.png") -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=32, leftMargin=32, topMargin=28, bottomMargin=32)
    styles = getSampleStyleSheet()
    story = []

    s_titre = ParagraphStyle("Titre", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=12, textColor=colors.HexColor(couleur_marine))
    s_d = ParagraphStyle("Droite", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=10, alignment=TA_RIGHT, textColor=colors.HexColor(couleur_marine))
    s_l = ParagraphStyle("Gauche", parent=styles["Normal"], fontName="Helvetica", fontSize=9.5)
    s_r = ParagraphStyle("DroiteVal", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=9.5, alignment=TA_RIGHT)

    entete = Table(
        [[
            Paragraph("École Privée Diaratigui COULIBALY<br/><font size=8.5 color='#5B5B5B'>CAP Kalaban-Coro</font>", s_titre),
            Paragraph(f"REÇU<br/><font size=9 color='#5B5B5B'>N° {paiement['numero_recu']}</font>", s_d),
        ]],
        colWidths=[340, 190],
    )
    entete.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 1.5, colors.HexColor(couleur_marine)), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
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
    story.append(Table([[Paragraph("Le parent / l'élève", s_l), Paragraph("La comptabilité (cachet)", s_r)]], colWidths=[265, 265]))

    doc.build(story)
    buffer.seek(0)
    return buffer.getvalue()


def _prochain_numero_recu(supabase, annee_courante: int) -> str:
    prefixe = f"REC-{annee_courante}-"
    try:
        res = supabase.table("paiements").select("numero_recu").like("numero_recu", f"{prefixe}%").execute()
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
    st.title("Comptabilité")
    tab_enc, tab_jour, tab_sit = st.tabs([
        "Encaisser une mensualité",
        "Journal des paiements",
        "Situation par classe",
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

    with tab_enc:
        recu_actif = st.session_state.get("recu_paiement_actif")
        if recu_actif:
            st.success(f"Paiement enregistré — Reçu **{recu_actif['numero_recu']}**.")
            total_cumule = sum(float(p.get("montant") or 0) for p in paiements_annee if str(p.get("eleve_id")) == str(recu_actif["eleve_id"]))
            reste = max(0.0, TOTAL_ANNUEL_FCFA - total_cumule)
            pdf_bytes = generer_recu_pdf(recu_actif, total_cumule, reste, couleur_marine, couleur_or)

            c1, c2, c3 = st.columns(3)
            with c1:
                if st.button("🖨️ Imprimer", use_container_width=True):
                    components.html("<script>window.print();</script>", height=0)
            with c2:
                st.download_button("📄 Télécharger PDF", data=pdf_bytes, file_name=f"{recu_actif['numero_recu']}.pdf", mime="application/pdf", type="primary", use_container_width=True)
            with c3:
                if st.button("Nouveau paiement", use_container_width=True):
                    st.session_state.pop("recu_paiement_actif", None)
                    st.rerun()
            return

        if df_eleves.empty:
            st.warning("Aucun élève enregistré.")
            return

        recherche = st.text_input("Rechercher un élève (nom ou prénom)", placeholder="Ex. : Coulibaly").strip().lower()
        df_match = df_eleves.copy()
        if recherche:
            masque = (
                df_match["nom"].astype(str).str.lower().str.contains(recherche, na=False)
                | df_match["prenom"].astype(str).str.lower().str.contains(recherche, na=False)
            )
            df_match = df_match[masque]

        if df_match.empty:
            st.info("Aucun élève correspondant.")
            return

        options = {f"{r['nom']} {r['prenom']} — {r['classe']}": r for _, r in df_match.iterrows()}
        choix = st.selectbox("Sélectionner l'élève :", list(options.keys()))
        eleve = options[choix]
        eleve_id = str(eleve["id"])

        paiements_eleve = [p for p in paiements_annee if str(p.get("eleve_id")) == eleve_id]
        mois_payes = {p.get("mois") for p in paiements_eleve}
        total_verse = sum(float(p.get("montant") or 0) for p in paiements_eleve)
        reste_actuel = max(0.0, TOTAL_ANNUEL_FCFA - total_verse)

        m1, m2, m3 = st.columns(3)
        m1.metric("Mois réglés", f"{len(mois_payes)}/9")
        m2.metric("Total versé", formater_fcfa(total_verse))
        m3.metric("Reste à payer", formater_fcfa(reste_actuel))

        mois_dispos = [m for m in MOIS_MENSUALITES if m not in mois_payes] or MOIS_MENSUALITES
        with st.form("form_compta_module"):
            mois_sel = st.selectbox("Mois concerné", mois_dispos)
            montant_sel = st.number_input("Montant versé (FCFA)", min_value=0, value=MENSUALITE_FCFA, step=500)
            date_sel = st.date_input("Date du paiement", value=datetime.now().date())
            mode_sel = st.selectbox("Mode de paiement", ["Espèces", "Orange Money", "Virement", "Chèque"])
            valider = st.form_submit_button("Enregistrer et générer le reçu", type="primary")

        if valider and montant_sel > 0:
            payload = {
                "numero_recu": _prochain_numero_recu(supabase, datetime.now().year),
                "eleve_id": eleve_id,
                "nom": eleve["nom"],
                "prenom": eleve["prenom"],
                "classe": eleve["classe"],
                "annee_scolaire": annee_scolaire,
                "trimestre": trimestre,
                "mois": mois_sel,
                "montant": float(montant_sel),
                "mode_paiement": mode_sel,
                "date_paiement": str(date_sel),
                "caissier": utilisateur,
            }
            supabase.table("paiements").insert(payload).execute()
            st.session_state["recu_paiement_actif"] = payload
            st.rerun()

    with tab_jour:
        if not paiements_annee:
            st.info("Aucun paiement enregistré.")
        else:
            df_j = pd.DataFrame(paiements_annee)
            st.dataframe(df_j[["date_paiement", "numero_recu", "nom", "prenom", "classe", "mois", "montant", "mode_paiement"]], use_container_width=True, hide_index=True)

    with tab_sit:
        if not df_eleves.empty:
            lignes = []
            for c in classes:
                eff = len(df_eleves[df_eleves["classe"] == c])
                enc = sum(float(p.get("montant") or 0) for p in paiements_annee if p.get("classe") == c)
                attendu = eff * TOTAL_ANNUEL_FCFA
                lignes.append({"Classe": c, "Effectif": eff, "Attendu": int(attendu), "Encaissé": int(enc), "Reste": int(max(0.0, attendu - enc))})
            st.dataframe(pd.DataFrame(lignes), use_container_width=True, hide_index=True)