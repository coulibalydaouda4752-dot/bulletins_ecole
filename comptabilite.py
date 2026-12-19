import base64
import html
import io
import os
import unicodedata
from datetime import datetime

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import HRFlowable, Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

# ==========================================
# CONSTANTES
# ==========================================
MOIS_MENSUALITES = [
    "Octobre", "Novembre", "Décembre", "Janvier", "Février",
    "Mars", "Avril", "Mai", "Juin",
]
MENSUALITE_FCFA = 15000
TOTAL_ANNUEL_FCFA = MENSUALITE_FCFA * len(MOIS_MENSUALITES)
MODES_PAIEMENT = ["Espèces", "Orange Money", "Virement", "Chèque"]


# ==========================================
# OUTILS
# ==========================================
def formater_fcfa(montant: float) -> str:
    return f"{float(montant):,.0f}".replace(",", " ") + " FCFA"


def _n(montant: float) -> str:
    """Nombre avec espace insécable comme séparateur de milliers (sans l'unité)."""
    return f"{float(montant):,.0f}".replace(",", "\u00a0")


def _e(texte) -> str:
    return html.escape(str(texte if texte is not None else ""))


def _normaliser(texte: str) -> str:
    """Minuscule sans accents, pour une recherche tolérante."""
    return unicodedata.normalize("NFD", str(texte)).encode("ascii", "ignore").decode().lower()


def _date_fr(iso: str) -> str:
    try:
        return datetime.strptime(str(iso)[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        return str(iso)


def _chemin_logo():
    dossier = os.path.dirname(os.path.abspath(__file__))
    try:
        for nom in sorted(os.listdir(dossier)):
            base, ext = os.path.splitext(nom)
            if base.lower() == "logo" and ext.lower() in (".png", ".jpg", ".jpeg"):
                return os.path.join(dossier, nom)
    except OSError:
        pass
    return None


def _logo_base64():
    chemin = _chemin_logo()
    if not chemin:
        return None
    try:
        with open(chemin, "rb") as f:
            data = base64.b64encode(f.read()).decode()
        mime = "image/png" if chemin.lower().endswith(".png") else "image/jpeg"
        return f"data:{mime};base64,{data}"
    except OSError:
        return None


# ==========================================
# STYLE (tout est limité au volet Comptabilité)
# ==========================================
CSS_COMPTA = """
<style>
.cpt-titre{display:flex;align-items:center;gap:1.1rem;margin:0 0 .6rem 0}
.cpt-titre h1{margin:0 !important;padding:0 !important;font-family:'Lora',serif !important;
  color:#C89B3C !important;font-size:2.8rem !important;font-weight:700 !important}

/* Onglets */
.st-key-cpt_root button[data-baseweb="tab"]{font-size:1.05rem;color:#E8ECF3}
.st-key-cpt_root button[data-baseweb="tab"][aria-selected="true"]{color:#FF6B78}
.st-key-cpt_root [data-baseweb="tab-highlight"]{background-color:#FF6B78 !important}
.st-key-cpt_root [data-baseweb="tab-border"]{background-color:#2E4E7C !important}

/* Carte principale */
.st-key-cpt_card{border:1px solid #2E4E7C;border-radius:12px;padding:1.5rem 1.5rem 1.7rem}

/* Libellés et champs */
.st-key-cpt_root label p,.cpt-lbl{font-size:1rem !important;color:#E8ECF3 !important;font-weight:400 !important}
.cpt-lbl{margin:0 0 .45rem 0}
.st-key-cpt_root [data-baseweb="input"],
.st-key-cpt_root [data-baseweb="base-input"]{background-color:#2D2A26 !important;border-color:#3D3A35 !important;
  border-radius:10px !important;min-height:56px}
.st-key-cpt_root [data-baseweb="input"]:focus-within{border-color:#FF6B78 !important}
.st-key-cpt_root input{color:#FFFFFF !important;font-size:1.1rem !important;background:transparent !important}
.st-key-cpt_root [data-testid="stNumberInput"] button{background:#2D2A26 !important;color:#E8ECF3 !important}

/* Liste de résultats de recherche */
.st-key-cpt_res{background:#1C1B1A;border:1px solid #3A3835;border-radius:12px;padding:.5rem;
  box-shadow:0 12px 32px rgba(0,0,0,.45);margin-top:-.4rem}
.st-key-cpt_res button{width:100%;height:56px;justify-content:flex-start !important;background:transparent !important;
  border:none !important;color:#FFFFFF !important;font-size:1.1rem;border-radius:8px}
.st-key-cpt_res button:hover{background:#2F2D2A !important}
.st-key-cpt_res button p{text-align:left;width:100%;color:#FFFFFF !important}
.cpt-aucun{background:#1C1B1A;border:1px solid #3A3835;border-radius:12px;padding:1.1rem 1.4rem;color:#B9C4D6;
  font-size:1.05rem;margin-top:-.4rem}
.cpt-vide{border:1px dashed #2E4E7C;border-radius:12px;min-height:200px;display:flex;align-items:center;
  justify-content:center;text-align:center;color:#B9C4D6;padding:0 3rem;font-size:1.1rem}

/* Fiche élève */
.cpt-sum{display:flex;align-items:center;gap:1.25rem;background:#13294B;border:1px solid #223A63;
  border-radius:12px;padding:1rem 1.25rem;flex-wrap:wrap}
.cpt-av{width:60px;height:60px;flex:none;border-radius:50%;background:#C89B3C;color:#13294B;
  font-family:'Lora',serif;font-weight:700;font-size:1.4rem;display:flex;align-items:center;justify-content:center}
.cpt-sum-id{flex:1;min-width:200px}
.cpt-sum-nom{font-size:1.5rem;font-weight:700;color:#F2EFE6}
.cpt-sum-sub{color:#B9C4D6;font-size:1rem}
.cpt-stats{display:flex;gap:.75rem;flex-wrap:wrap}
.cpt-stat{background:#0E2240;border:1px solid #2E4E7C;border-radius:10px;padding:.5rem 1rem;min-width:110px}
.cpt-stat span{display:block;font-size:.8rem;color:#B9C4D6}
.cpt-stat b{font-size:1.25rem;color:#F2EFE6}
.cpt-stat.reste b{color:#FFB3BA}

/* Pastilles des mois */
.cpt-mois-paye{height:64px;border-radius:10px;background:#173B34;border:1px solid #2F6B5C;display:flex;
  flex-direction:column;align-items:center;justify-content:center;gap:2px}
.cpt-mois-paye b{color:#F2EFE6;font-size:1rem;font-weight:600}
.cpt-mois-paye span{font-size:.8rem;color:#8FE0C4}
.st-key-cpt_root [class*="st-key-cpt_mois_"] button,
.st-key-cpt_root [class*="st-key-cpt_mode_"] button{width:100%;border-radius:10px;font-size:1rem;white-space:nowrap}
.st-key-cpt_root [class*="st-key-cpt_mois_"] button{height:64px}
.st-key-cpt_root [class*="st-key-cpt_mode_"] button{height:56px}
.st-key-cpt_root [class*="st-key-cpt_mois_free_"] button,
.st-key-cpt_root [class*="st-key-cpt_mode_free_"] button{background:#2D2A26 !important;border:1px solid #3D3A35 !important;
  color:#E8ECF3 !important;font-weight:600}
.st-key-cpt_root [class*="st-key-cpt_mois_free_"] button:hover,
.st-key-cpt_root [class*="st-key-cpt_mode_free_"] button:hover{border-color:#FF6B78 !important}
.st-key-cpt_root [class*="st-key-cpt_mois_sel_"] button,
.st-key-cpt_root [class*="st-key-cpt_mode_sel_"] button{background:#C8323F !important;border:1px solid #FF6B78 !important;
  color:#FFFFFF !important;font-weight:700}
.st-key-cpt_root [class*="st-key-cpt_mois_"] button p,
.st-key-cpt_root [class*="st-key-cpt_mode_"] button p{color:inherit !important}

/* Boutons principaux (rouge, comme la maquette) */
.st-key-cpt_root button[kind="primary"],
.st-key-cpt_root button[data-testid="stBaseButton-primary"]{background-color:#C8323F !important;
  border:1px solid #C8323F !important;color:#FFFFFF !important;font-weight:700;border-radius:10px;min-height:56px;font-size:1.05rem}
.st-key-cpt_root button[kind="primary"]:hover,
.st-key-cpt_root button[data-testid="stBaseButton-primary"]:hover{filter:brightness(1.12)}
.st-key-cpt_root button[kind="primary"] p,
.st-key-cpt_root button[data-testid="stBaseButton-primary"] p{color:#FFFFFF !important}
.st-key-cpt_actions button:not([kind="primary"]):not([data-testid="stBaseButton-primary"]){min-height:56px;border-radius:10px;
  background:#2D2A26 !important;border:1px solid #3D3A35 !important;color:#E8ECF3 !important;font-weight:600}
.st-key-cpt_actions button:not([kind="primary"]):not([data-testid="stBaseButton-primary"]):hover{border-color:#FF6B78 !important}
.cpt-reste-note{color:#B9C4D6;font-size:1rem;padding-top:1rem}
.cpt-reste-note b{color:#F2EFE6}

/* Reçu */
.cpt-ok{background:#173B34;border:1px solid #2F6B5C;border-radius:12px;padding:1.1rem 1.25rem;margin-bottom:1rem}
.cpt-ok b{display:block;color:#8FE0C4;font-size:1.2rem;margin-bottom:.4rem}
.cpt-ok span{color:#F2EFE6;line-height:1.45}
.cpt-papier{background:#FBF8F1;color:#1D2433;border-radius:6px;padding:2rem 2.25rem;
  box-shadow:0 16px 40px rgba(0,0,0,.4);max-width:640px;font-family:'Inter',sans-serif}
.cpt-p-head{display:flex;justify-content:space-between;align-items:center;gap:1rem;padding-bottom:.9rem;
  border-bottom:2px solid #1D2433}
.cpt-p-id{display:flex;align-items:center;gap:.8rem}
.cpt-p-id img{width:54px;height:54px;object-fit:contain}
.cpt-p-ecole{font-family:'Lora',serif;font-weight:700;font-size:1.2rem;line-height:1.25;color:#1D2433}
.cpt-p-num{text-align:right}
.cpt-p-num b{display:block;font-family:'Lora',serif;font-size:1.4rem;letter-spacing:.06em;color:#1D2433}
.cpt-p-num span{font-size:.85rem;color:#5B6577}
.cpt-p-row{display:flex;justify-content:space-between;gap:1rem;padding:.55rem 0;border-bottom:1px dotted #CFC6B3;color:#1D2433}
.cpt-p-row span{color:#5B6577}
.cpt-p-total{margin:1rem 0;background:#1D2433;border-radius:6px;padding:.9rem 1.1rem;display:flex;
  justify-content:space-between;align-items:center}
.cpt-p-total span,.cpt-p-total b{color:#FBF8F1}
.cpt-p-total b{font-family:'Lora',serif;font-size:1.8rem}
.cpt-p-sit{display:flex;gap:1.5rem;flex-wrap:wrap;font-size:.95rem;color:#5B6577}
.cpt-p-sit b{color:#1D2433}
.cpt-p-sig{display:flex;justify-content:space-between;gap:2rem;margin-top:2.2rem;font-size:.85rem;color:#5B6577}
.cpt-p-sig div{width:45%;border-top:1px solid #1D2433;padding-top:.35rem;text-align:center}
.cpt-p-foot{margin-top:1.2rem;text-align:center;font-size:.8rem;color:#5B6577}

/* Impression : seul le reçu est imprimé */
@media print{
  section[data-testid="stSidebar"],header,[data-testid="stHeader"],[data-testid="stToolbar"],
  .st-key-cpt_actions,.cpt-ok,.cpt-titre,[data-baseweb="tab-list"],h3{display:none !important}
  .stApp{background:#FFFFFF !important}
  .cpt-papier{box-shadow:none;max-width:100%}
}
</style>
"""


# ==========================================
# REÇU PDF
# ==========================================
def generer_recu_pdf(paiement: dict, total_cumule: float, reste: float, couleur_marine: str, couleur_or: str, logo_path: str = None) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=32, leftMargin=32, topMargin=28, bottomMargin=32)
    styles = getSampleStyleSheet()
    story = []

    s_titre = ParagraphStyle("Titre", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=12, leading=15, textColor=colors.HexColor(couleur_marine))
    s_d = ParagraphStyle("Droite", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=11, leading=14, alignment=TA_RIGHT, textColor=colors.HexColor(couleur_marine))
    s_l = ParagraphStyle("Gauche", parent=styles["Normal"], fontName="Helvetica", fontSize=9.5)
    s_r = ParagraphStyle("DroiteVal", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=9.5, alignment=TA_RIGHT)

    logo = logo_path or _chemin_logo()
    bloc_ecole = Paragraph("École Privée Diaratigui COULIBALY<br/><font size=8.5 color='#5B5B5B'>CAP Kalaban-Coro</font>", s_titre)
    if logo:
        try:
            cellule_gauche = Table([[Image(logo, width=44, height=44), bloc_ecole]], colWidths=[52, 288])
            cellule_gauche.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
        except Exception:
            cellule_gauche = bloc_ecole
    else:
        cellule_gauche = bloc_ecole

    entete = Table(
        [[
            cellule_gauche,
            Paragraph(f"REÇU<br/><font size=9 color='#5B5B5B'>N° {paiement['numero_recu']}</font>", s_d),
        ]],
        colWidths=[340, 190],
    )
    entete.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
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
            ["Année scolaire", paiement.get("annee_scolaire", "")],
            ["Objet", f"Mensualité de {paiement['mois']}"],
            ["Mode de paiement", paiement["mode_paiement"]],
            ["Date", _date_fr(paiement["date_paiement"])],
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
    story.append(Spacer(1, 10))

    s_montant = ParagraphStyle("Montant", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=14, leading=18, textColor=colors.white)
    s_montant_d = ParagraphStyle("MontantD", parent=s_montant, alignment=TA_RIGHT)
    bandeau = Table(
        [[Paragraph("Montant reçu", s_montant), Paragraph(formater_fcfa(paiement["montant"]), s_montant_d)]],
        colWidths=[265, 265],
    )
    bandeau.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(couleur_marine)),
        ("PADDING", (0, 0), (-1, -1), 10),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(bandeau)
    story.append(Spacer(1, 8))
    story.append(Paragraph(
        f"Total versé à ce jour : <b>{formater_fcfa(total_cumule)}</b> &nbsp;&nbsp;|&nbsp;&nbsp; "
        f"Reste à payer : <b>{formater_fcfa(reste)}</b>", s_l))
    story.append(Spacer(1, 34))
    story.append(Table([[Paragraph("Le parent / l'élève", s_l), Paragraph("La comptabilité (cachet)", s_r)]], colWidths=[265, 265]))
    story.append(Spacer(1, 18))
    story.append(Paragraph("<font size=8 color='#5B5B5B'>Merci de conserver ce reçu comme justificatif de paiement.</font>", s_l))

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


# ==========================================
# CALLBACKS (exécutés avant le rechargement de la page)
# ==========================================
def _choisir_eleve(eleve_id: str, nom_complet: str):
    st.session_state["cpt_eleve_id"] = eleve_id
    st.session_state["cpt_sel_nom"] = nom_complet
    st.session_state["cpt_q"] = nom_complet
    st.session_state["cpt_mois"] = None
    st.session_state["cpt_montant"] = MENSUALITE_FCFA


def _choisir_mois(i: int):
    st.session_state["cpt_mois"] = i


def _choisir_mode(mode: str):
    st.session_state["cpt_mode"] = mode


def _nouveau_paiement():
    for cle in ("recu_paiement_actif", "cpt_eleve_id", "cpt_sel_nom", "cpt_mois"):
        st.session_state.pop(cle, None)
    st.session_state["cpt_q"] = ""
    st.session_state["cpt_montant"] = MENSUALITE_FCFA
    st.session_state["cpt_mode"] = MODES_PAIEMENT[0]


# ==========================================
# BLOCS HTML
# ==========================================
def _html_fiche_eleve(eleve, nb_mois, total_verse, reste):
    initiales = (str(eleve["prenom"])[:1] + str(eleve["nom"])[:1]).upper()
    return (
        '<div class="cpt-sum">'
        f'<div class="cpt-av">{_e(initiales)}</div>'
        '<div class="cpt-sum-id">'
        f'<div class="cpt-sum-nom">{_e(eleve["nom"])} {_e(eleve["prenom"])}</div>'
        f'<div class="cpt-sum-sub">{_e(eleve["classe"])} · Mensualité : {_n(MENSUALITE_FCFA)} FCFA</div>'
        '</div>'
        '<div class="cpt-stats">'
        f'<div class="cpt-stat"><span>Mois réglés</span><b>{nb_mois} / {len(MOIS_MENSUALITES)}</b></div>'
        f'<div class="cpt-stat"><span>Total versé</span><b>{_n(total_verse)} F</b></div>'
        f'<div class="cpt-stat reste"><span>Reste à payer</span><b>{_n(reste)} F</b></div>'
        '</div></div>'
    )


def _html_recu(paiement, total_cumule, reste):
    logo = _logo_base64()
    img = f'<img src="{logo}" alt="Logo">' if logo else ""
    lignes = [
        ("Élève", f'{paiement["nom"]} {paiement["prenom"]}'),
        ("Classe", paiement["classe"]),
        ("Année scolaire", paiement.get("annee_scolaire", "")),
        ("Objet", f'Mensualité de {paiement["mois"]}'),
        ("Mode de paiement", paiement["mode_paiement"]),
        ("Date", _date_fr(paiement["date_paiement"])),
    ]
    rows = "".join(f'<div class="cpt-p-row"><span>{_e(k)}</span><b>{_e(v)}</b></div>' for k, v in lignes)
    return (
        '<div class="cpt-papier">'
        '<div class="cpt-p-head">'
        f'<div class="cpt-p-id">{img}<div class="cpt-p-ecole">École Privée<br>Diaratigui COULIBALY</div></div>'
        f'<div class="cpt-p-num"><b>REÇU</b><span>N° {_e(paiement["numero_recu"])}</span></div>'
        '</div>'
        f'{rows}'
        f'<div class="cpt-p-total"><span>Montant reçu</span><b>{_n(paiement["montant"])} FCFA</b></div>'
        f'<div class="cpt-p-sit"><div>Total versé à ce jour : <b>{_n(total_cumule)} FCFA</b></div>'
        f'<div>Reste à payer : <b>{_n(reste)} FCFA</b></div></div>'
        '<div class="cpt-p-sig"><div>Le parent / l\'élève</div><div>La comptabilité (cachet)</div></div>'
        '<div class="cpt-p-foot">Merci de conserver ce reçu comme justificatif de paiement.</div>'
        '</div>'
    )


# ==========================================
# ONGLET 1 : ENCAISSER UNE MENSUALITÉ
# ==========================================
def _ecran_recu(recu, paiements_annee, couleur_marine, couleur_or):
    st.subheader("Reçu de paiement")
    total_cumule = sum(float(p.get("montant") or 0) for p in paiements_annee if str(p.get("eleve_id")) == str(recu["eleve_id"]))
    reste = max(0.0, TOTAL_ANNUEL_FCFA - total_cumule)
    pdf_bytes = generer_recu_pdf(recu, total_cumule, reste, couleur_marine, couleur_or)

    col_g, col_d = st.columns([1, 2], gap="large")
    with col_g:
        st.markdown(
            f'<div class="cpt-ok"><b>✓ Paiement enregistré</b><span>La mensualité de {_e(recu["mois"])} de '
            f'{_e(recu["nom"])} {_e(recu["prenom"])} a été ajoutée au journal des paiements.</span></div>',
            unsafe_allow_html=True,
        )
        with st.container(key="cpt_actions"):
            if st.button("Imprimer le reçu", type="primary", use_container_width=True, key="cpt_print"):
                components.html("<script>window.parent.print();</script>", height=0)
            st.download_button(
                "Télécharger en PDF", data=pdf_bytes, file_name=f"{recu['numero_recu']}.pdf",
                mime="application/pdf", use_container_width=True, key="cpt_pdf",
            )
            st.button("Nouveau paiement", use_container_width=True, key="cpt_nouveau", on_click=_nouveau_paiement)
    with col_d:
        st.markdown(_html_recu(recu, total_cumule, reste), unsafe_allow_html=True)


def _ecran_encaissement(supabase, df_eleves, paiements_annee, annee_scolaire, trimestre, utilisateur):
    st.subheader("Encaisser une mensualité")

    if df_eleves.empty:
        st.warning("Aucun élève enregistré.")
        return

    st.session_state.setdefault("cpt_q", "")
    st.session_state.setdefault("cpt_mode", MODES_PAIEMENT[0])
    st.session_state.setdefault("cpt_montant", MENSUALITE_FCFA)

    with st.container(key="cpt_card"):
        # ---- Recherche ----
        st.markdown('<div class="cpt-lbl">Rechercher un élève (nom ou prénom)</div>', unsafe_allow_html=True)
        q_brut = st.text_input(
            "Rechercher un élève", key="cpt_q", placeholder="Tapez le nom de l'élève…",
            label_visibility="collapsed",
        )
        q = _normaliser(q_brut.strip())

        eleve_id = st.session_state.get("cpt_eleve_id")
        if eleve_id and q_brut.strip() != str(st.session_state.get("cpt_sel_nom", "")).strip():
            # L'utilisateur a modifié le texte : on annule la sélection
            eleve_id = None
            st.session_state.pop("cpt_eleve_id", None)
            st.session_state["cpt_mois"] = None

        eleve = None
        if eleve_id:
            trouves = df_eleves[df_eleves["id"].astype(str) == str(eleve_id)]
            if not trouves.empty:
                eleve = trouves.iloc[0]

        if eleve is None:
            if q:
                mots = q.split()
                resultats = []
                for _, r in df_eleves.iterrows():
                    meule = _normaliser(f"{r['nom']} {r['prenom']} {r['prenom']} {r['nom']}")
                    if all(m in meule for m in mots):
                        resultats.append(r)
                if resultats:
                    with st.container(key="cpt_res"):
                        for r in resultats[:8]:
                            nom_complet = f"{r['nom']} {r['prenom']}"
                            st.button(
                                f"**{r['nom']}** {r['prenom']}  ·  {r['classe']}",
                                key=f"cpt_res_{r['id']}", use_container_width=True,
                                on_click=_choisir_eleve, args=(str(r["id"]), nom_complet),
                            )
                    if len(resultats) > 8:
                        st.caption(f"{len(resultats) - 8} autre(s) résultat(s) : précisez votre recherche.")
                else:
                    st.markdown('<div class="cpt-aucun">Aucun élève trouvé pour cette recherche.</div>', unsafe_allow_html=True)
            else:
                st.markdown(
                    '<div class="cpt-vide">Tapez le nom d\'un élève puis sélectionnez-le dans la liste : '
                    'sa situation de paiement et le formulaire de saisie apparaîtront ici.</div>',
                    unsafe_allow_html=True,
                )
            return

        # ---- Situation de l'élève ----
        eleve_id = str(eleve["id"])
        paiements_eleve = [p for p in paiements_annee if str(p.get("eleve_id")) == eleve_id]
        mois_payes = {p.get("mois") for p in paiements_eleve}
        total_verse = sum(float(p.get("montant") or 0) for p in paiements_eleve)
        reste_actuel = max(0.0, TOTAL_ANNUEL_FCFA - total_verse)

        st.markdown(_html_fiche_eleve(eleve, len(mois_payes), total_verse, reste_actuel), unsafe_allow_html=True)

        libres = [i for i, m in enumerate(MOIS_MENSUALITES) if m not in mois_payes]
        idx = st.session_state.get("cpt_mois")
        if idx is None or MOIS_MENSUALITES[idx] in mois_payes:
            idx = libres[0] if libres else None
            st.session_state["cpt_mois"] = idx

        # ---- Mois concerné ----
        st.markdown('<div class="cpt-lbl" style="margin-top:.6rem">Mois concerné</div>', unsafe_allow_html=True)
        cols_mois = st.columns(len(MOIS_MENSUALITES), gap="small")
        for i, mois in enumerate(MOIS_MENSUALITES):
            with cols_mois[i]:
                if mois in mois_payes:
                    st.markdown(f'<div class="cpt-mois-paye"><b>{mois}</b><span>Payé</span></div>', unsafe_allow_html=True)
                elif i == idx:
                    st.button(mois, key=f"cpt_mois_sel_{i}", use_container_width=True, on_click=_choisir_mois, args=(i,))
                else:
                    st.button(mois, key=f"cpt_mois_free_{i}", use_container_width=True, on_click=_choisir_mois, args=(i,))

        if idx is None:
            st.success("✅ Les 9 mensualités de cet élève sont toutes réglées.")
            return

        # ---- Montant / Date / Mode ----
        c_montant, c_date, c_mode = st.columns([1, 1, 2.4], gap="medium")
        with c_montant:
            montant = st.number_input("Montant versé (FCFA)", min_value=0, step=500, key="cpt_montant")
        with c_date:
            date_paiement = st.date_input("Date du paiement", value=datetime.now().date(), format="DD/MM/YYYY", key="cpt_date")
        with c_mode:
            st.markdown('<div class="cpt-lbl">Mode de paiement</div>', unsafe_allow_html=True)
            cols_mode = st.columns(len(MODES_PAIEMENT), gap="small")
            for j, mode in enumerate(MODES_PAIEMENT):
                with cols_mode[j]:
                    etat = "sel" if st.session_state["cpt_mode"] == mode else "free"
                    st.button(mode, key=f"cpt_mode_{etat}_{j}", use_container_width=True, on_click=_choisir_mode, args=(mode,))

        # ---- Validation ----
        c_btn, c_note = st.columns([1.3, 1.7], gap="medium")
        with c_btn:
            valider = st.button("Enregistrer le paiement et générer le reçu", type="primary", use_container_width=True, key="cpt_submit")
        with c_note:
            reste_apres = max(0.0, TOTAL_ANNUEL_FCFA - total_verse - float(montant))
            st.markdown(
                f'<div class="cpt-reste-note">Reste à payer après ce paiement : <b>{_n(reste_apres)} FCFA</b></div>',
                unsafe_allow_html=True,
            )

        if valider:
            if montant <= 0:
                st.error("Le montant doit être supérieur à 0.")
                return
            payload = {
                "numero_recu": _prochain_numero_recu(supabase, datetime.now().year),
                "eleve_id": eleve_id,
                "nom": eleve["nom"],
                "prenom": eleve["prenom"],
                "classe": eleve["classe"],
                "annee_scolaire": annee_scolaire,
                "trimestre": trimestre,
                "mois": MOIS_MENSUALITES[idx],
                "montant": float(montant),
                "mode_paiement": st.session_state["cpt_mode"],
                "date_paiement": str(date_paiement),
                "caissier": utilisateur,
            }
            try:
                supabase.table("paiements").insert(payload).execute()
            except Exception as e:
                st.error(f"❌ Échec de l'enregistrement du paiement : {e}")
                return
            st.session_state["recu_paiement_actif"] = payload
            st.rerun()


# ==========================================
# POINT D'ENTRÉE
# ==========================================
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
    st.markdown(CSS_COMPTA, unsafe_allow_html=True)

    with st.container(key="cpt_root"):
        st.markdown(
            '<div class="cpt-titre">'
            '<svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="#C89B3C" stroke-width="1.6" '
            'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            '<ellipse cx="12" cy="6" rx="8" ry="3"/><path d="M4 6v6c0 1.7 3.6 3 8 3s8-1.3 8-3V6"/>'
            '<path d="M4 12v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6"/></svg>'
            '<h1>Comptabilité</h1></div>',
            unsafe_allow_html=True,
        )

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
                _ecran_recu(recu_actif, paiements_annee, couleur_marine, couleur_or)
            else:
                _ecran_encaissement(supabase, df_eleves, paiements_annee, annee_scolaire, trimestre, utilisateur)

        with tab_jour:
            st.subheader("Journal des paiements")
            if not paiements_annee:
                st.info("Aucun paiement enregistré.")
            else:
                df_j = pd.DataFrame(paiements_annee)
                total_enc = float(df_j["montant"].astype(float).sum())
                m1, m2 = st.columns(2)
                m1.metric("Total encaissé", formater_fcfa(total_enc))
                m2.metric("Nombre de paiements", len(df_j))
                df_aff = df_j[["date_paiement", "numero_recu", "nom", "prenom", "classe", "mois", "montant", "mode_paiement"]].rename(columns={
                    "date_paiement": "Date", "numero_recu": "N° reçu", "nom": "Nom", "prenom": "Prénom",
                    "classe": "Classe", "mois": "Mois", "montant": "Montant (FCFA)", "mode_paiement": "Mode",
                })
                st.dataframe(df_aff, use_container_width=True, hide_index=True)

        with tab_sit:
            st.subheader("Situation par classe")
            if df_eleves.empty:
                st.info("Aucun élève enregistré.")
            else:
                lignes = []
                for c in classes:
                    eff = len(df_eleves[df_eleves["classe"] == c])
                    enc = sum(float(p.get("montant") or 0) for p in paiements_annee if p.get("classe") == c)
                    attendu = eff * TOTAL_ANNUEL_FCFA
                    taux = (enc / attendu * 100) if attendu else 0.0
                    lignes.append({
                        "Classe": c, "Effectif": eff, "Attendu": int(attendu), "Encaissé": int(enc),
                        "Reste": int(max(0.0, attendu - enc)), "Recouvrement (%)": round(taux, 1),
                    })
                st.dataframe(pd.DataFrame(lignes), use_container_width=True, hide_index=True)
