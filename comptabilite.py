import base64
import html
import io
import os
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
MODES_PAIEMENT = ["Espèces", "Orange Money", "Virement", "Chèque"]
TOUS_LES_MOIS = "Année complète"

SQL_TARIFS = """create table if not exists tarifs_mensualites (
  id bigint generated always as identity primary key,
  annee_scolaire text not null,
  classe text not null,
  mois text not null,
  montant numeric not null default 0,
  unique (annee_scolaire, classe, mois)
);
alter table tarifs_mensualites disable row level security;"""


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


def _logo_base64(chemin=None):
    chemin = chemin or _chemin_logo()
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
# TARIFS ET SITUATION D'UN ÉLÈVE
# ==========================================
def _charger_tarifs(supabase, annee_scolaire):
    """Retourne ({classe: {mois: montant}}, table_disponible)."""
    tarifs = {}
    try:
        res = supabase.table("tarifs_mensualites").select("*").eq("annee_scolaire", annee_scolaire).execute()
        for r in (res.data or []):
            tarifs.setdefault(r["classe"], {})[r["mois"]] = int(float(r["montant"]))
        return tarifs, True
    except Exception:
        return tarifs, False


def _tarif(tarifs, classe, mois):
    """Montant dû pour un mois : celui défini par l'administration (0 si rien n'est défini)."""
    return tarifs.get(classe, {}).get(mois, 0)


def _classe_configuree(tarifs, classe):
    """Vrai si l'administration a défini les montants de cette classe."""
    return bool(tarifs.get(classe))


def _html_alerte_montants(classe):
    return (
        '<div class="cpt-alerte">'
        f'<b>Le montant à payer pour la classe {_e(classe)} n\'est pas encore défini.</b><br>'
        'Ouvrez l\'onglet <b>Montants par classe</b>, fixez les montants de cette classe, '
        'puis revenez ici. (Si ce tableau n\'apparaît pas, suivez les instructions affichées dans cet onglet.)'
        '</div>'
    )


def _paye_par_mois(paiements):
    """{(eleve_id, mois): total versé} : plusieurs versements sur un même mois s'additionnent."""
    cumul = {}
    for p in paiements:
        cle = (str(p.get("eleve_id")), p.get("mois"))
        cumul[cle] = cumul.get(cle, 0.0) + float(p.get("montant") or 0)
    return cumul


def _situation_eleve(eleve_id, classe, paye, tarifs, mois_liste=None):
    """Dû, versé et reste (mois par mois puis total) pour les mois demandés."""
    mois_liste = mois_liste or MOIS_MENSUALITES
    par_mois, du, ver, reste, soldes = [], 0.0, 0.0, 0.0, 0
    for m in mois_liste:
        d = float(_tarif(tarifs, classe, m))
        p = float(paye.get((str(eleve_id), m), 0.0))
        r = max(0.0, d - p)
        par_mois.append({"mois": m, "du": d, "verse": p, "reste": r})
        du += d
        ver += p
        reste += r
        if r <= 0:
            soldes += 1
    return {"par_mois": par_mois, "du": du, "verse": ver, "reste": reste, "soldes": soldes}


def _statut(sit):
    if sit["reste"] <= 0:
        return "Soldé"
    if sit["verse"] <= 0:
        return "Impayé"
    return "Partiel"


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
.st-key-cpt_root [data-baseweb="select"] > div{background-color:#2D2A26 !important;border-color:#3D3A35 !important;
  border-radius:10px !important;min-height:56px;color:#FFFFFF}
.st-key-cpt_root [data-baseweb="input"]:focus-within,
.st-key-cpt_root [data-baseweb="select"] > div:focus-within{border-color:#FF6B78 !important}
.st-key-cpt_root input{color:#FFFFFF !important;font-size:1.1rem !important;background:transparent !important}
.st-key-cpt_root [data-baseweb="select"] div{font-size:1.05rem}
.st-key-cpt_root [data-testid="stNumberInput"] button{background:#2D2A26 !important;color:#E8ECF3 !important}
div[data-baseweb="popover"] ul[role="listbox"]{background:#1C1B1A !important}
div[data-baseweb="popover"] ul[role="listbox"] li:hover{background:#2F2D2A !important}

.cpt-vide{border:1px dashed #2E4E7C;border-radius:12px;min-height:180px;display:flex;align-items:center;
  justify-content:center;text-align:center;color:#B9C4D6;padding:0 3rem;font-size:1.1rem;margin-top:.6rem}

/* Fiche élève */
.cpt-sum{display:flex;align-items:center;gap:1.25rem;background:#13294B;border:1px solid #223A63;
  border-radius:12px;padding:1rem 1.25rem;flex-wrap:wrap;margin-top:.8rem}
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
.st-key-cpt_root [class*="st-key-cpt_mois_part_"] button{background:#4A3A16 !important;border:1px solid #8A6A1F !important;
  color:#F5C46B !important;font-weight:600}
.st-key-cpt_root [class*="st-key-cpt_mois_part_"] button:hover{border-color:#F5C46B !important}
.st-key-cpt_root [class*="st-key-cpt_mois_sel_"] button,
.st-key-cpt_root [class*="st-key-cpt_mode_sel_"] button{background:#C8323F !important;border:1px solid #FF6B78 !important;
  color:#FFFFFF !important;font-weight:700}
.st-key-cpt_root [class*="st-key-cpt_mois_"] button p,
.st-key-cpt_root [class*="st-key-cpt_mode_"] button p{color:inherit !important}
/* Évite que « Octobre », « Orange Money »… soient coupés en « Oc… », « Oran… » */
.st-key-cpt_root [class*="st-key-cpt_mois_"] button,
.st-key-cpt_root [class*="st-key-cpt_mode_"] button{padding-left:.15rem !important;padding-right:.15rem !important}
.st-key-cpt_root [class*="st-key-cpt_mois_"] button div,
.st-key-cpt_root [class*="st-key-cpt_mode_"] button div{overflow:visible !important;width:100%}
.st-key-cpt_root [class*="st-key-cpt_mois_"] button p,
.st-key-cpt_root [class*="st-key-cpt_mode_"] button p{overflow:visible !important;text-overflow:clip !important;
  white-space:nowrap !important;font-size:.88rem !important;text-align:center}
.cpt-alerte{background:#4A3A16;border:1px solid #8A6A1F;border-radius:12px;padding:1rem 1.25rem;color:#F5C46B;
  margin-top:.8rem;line-height:1.5}
.cpt-alerte b{color:#FFE2A8}
.cpt-legende{display:flex;gap:1.2rem;flex-wrap:wrap;font-size:.85rem;color:#B9C4D6;margin:.4rem 0 .2rem}
.cpt-legende i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:.4rem}
.cpt-mois-detail{background:#13294B;border:1px solid #223A63;border-radius:10px;padding:.7rem 1rem;color:#B9C4D6;
  margin:.4rem 0 1rem}
.cpt-mois-detail b{color:#F2EFE6}
.cpt-mois-detail b.rouge{color:#FFB3BA}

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
def generer_recu_pdf(paiement: dict, total_cumule: float, reste: float, couleur_marine: str, couleur_or: str,
                     logo_path: str = None, reste_mois: float = None) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=32, leftMargin=32, topMargin=28, bottomMargin=32)
    styles = getSampleStyleSheet()
    story = []

    s_titre = ParagraphStyle("Titre", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=12, leading=15, textColor=colors.HexColor(couleur_marine))
    s_d = ParagraphStyle("Droite", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=11, leading=14, alignment=TA_RIGHT, textColor=colors.HexColor(couleur_marine))
    s_l = ParagraphStyle("Gauche", parent=styles["Normal"], fontName="Helvetica", fontSize=9.5, leading=14)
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

    if reste_mois is not None:
        if reste_mois > 0:
            story.append(Paragraph(f"Reste à payer pour {paiement['mois']} : <b>{formater_fcfa(reste_mois)}</b>", s_l))
        else:
            story.append(Paragraph(f"Mensualité de {paiement['mois']} : <b>soldée</b>", s_l))
    story.append(Paragraph(
        f"Total versé à ce jour : <b>{formater_fcfa(total_cumule)}</b> &nbsp;&nbsp;|&nbsp;&nbsp; "
        f"Reste à payer sur l'année : <b>{formater_fcfa(reste)}</b>", s_l))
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
def _reset_eleve():
    """Quand on change de classe, on oublie l'élève choisi."""
    st.session_state["cpt_eleve_sel"] = None


def _choisir_mois(i: int):
    st.session_state["cpt_mois"] = i


def _choisir_mode(mode: str):
    st.session_state["cpt_mode"] = mode


def _nouveau_paiement():
    for cle in ("recu_paiement_actif", "cpt_mois", "cpt_mois_eleve", "cpt_montant_ctx"):
        st.session_state.pop(cle, None)
    st.session_state["cpt_eleve_sel"] = None
    st.session_state["cpt_mode"] = MODES_PAIEMENT[0]


# ==========================================
# BLOCS HTML
# ==========================================
def _html_fiche_eleve(eleve, sit):
    initiales = (str(eleve["prenom"])[:1] + str(eleve["nom"])[:1]).upper()
    return (
        '<div class="cpt-sum">'
        f'<div class="cpt-av">{_e(initiales)}</div>'
        '<div class="cpt-sum-id">'
        f'<div class="cpt-sum-nom">{_e(eleve["nom"])} {_e(eleve["prenom"])}</div>'
        f'<div class="cpt-sum-sub">{_e(eleve["classe"])} · Total annuel dû : {_n(sit["du"])} FCFA</div>'
        '</div>'
        '<div class="cpt-stats">'
        f'<div class="cpt-stat"><span>Mois soldés</span><b>{sit["soldes"]} / {len(MOIS_MENSUALITES)}</b></div>'
        f'<div class="cpt-stat"><span>Total versé</span><b>{_n(sit["verse"])} F</b></div>'
        f'<div class="cpt-stat reste"><span>Reste à payer</span><b>{_n(sit["reste"])} F</b></div>'
        '</div></div>'
    )


def _html_recu(paiement, total_cumule, reste, reste_mois, logo_path=None):
    logo = _logo_base64(logo_path)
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
    if reste_mois > 0:
        ligne_mois = f'<div>Reste pour {_e(paiement["mois"])} : <b>{_n(reste_mois)} FCFA</b></div>'
    else:
        ligne_mois = f'<div>Mensualité de {_e(paiement["mois"])} : <b>soldée</b></div>'
    return (
        '<div class="cpt-papier">'
        '<div class="cpt-p-head">'
        f'<div class="cpt-p-id">{img}<div class="cpt-p-ecole">École Privée<br>Diaratigui COULIBALY</div></div>'
        f'<div class="cpt-p-num"><b>REÇU</b><span>N° {_e(paiement["numero_recu"])}</span></div>'
        '</div>'
        f'{rows}'
        f'<div class="cpt-p-total"><span>Montant reçu</span><b>{_n(paiement["montant"])} FCFA</b></div>'
        f'<div class="cpt-p-sit">{ligne_mois}'
        f'<div>Total versé à ce jour : <b>{_n(total_cumule)} FCFA</b></div>'
        f'<div>Reste sur l\'année : <b>{_n(reste)} FCFA</b></div></div>'
        '<div class="cpt-p-sig"><div>Le parent / l\'élève</div><div>La comptabilité (cachet)</div></div>'
        '<div class="cpt-p-foot">Merci de conserver ce reçu comme justificatif de paiement.</div>'
        '</div>'
    )


# ==========================================
# ONGLET 1 : ENCAISSER UNE MENSUALITÉ
# ==========================================
def _ecran_recu(recu, paye, tarifs, couleur_marine, couleur_or, logo_path=None):
    st.subheader("Reçu de paiement")
    sit = _situation_eleve(recu["eleve_id"], recu["classe"], paye, tarifs)
    mois_info = next((m for m in sit["par_mois"] if m["mois"] == recu["mois"]), None)
    reste_mois = mois_info["reste"] if mois_info else 0.0
    pdf_bytes = generer_recu_pdf(recu, sit["verse"], sit["reste"], couleur_marine, couleur_or,
                                 logo_path=logo_path, reste_mois=reste_mois)

    col_g, col_d = st.columns([1, 2], gap="large")
    with col_g:
        if reste_mois > 0:
            detail = f" Il reste <b>{_n(reste_mois)} FCFA</b> à payer pour ce mois."
        else:
            detail = " Le mois est entièrement soldé."
        st.markdown(
            f'<div class="cpt-ok"><b>✓ Paiement enregistré</b><span>Versement de {_e(recu["mois"])} pour '
            f'{_e(recu["nom"])} {_e(recu["prenom"])}.{detail}</span></div>',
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
        st.markdown(_html_recu(recu, sit["verse"], sit["reste"], reste_mois, logo_path), unsafe_allow_html=True)


def _ecran_encaissement(supabase, df_eleves, classes, paye, tarifs, annee_scolaire, trimestre, utilisateur):
    st.subheader("Encaisser une mensualité")

    if df_eleves.empty:
        st.warning("Aucun élève enregistré.")
        return

    st.session_state.setdefault("cpt_mode", MODES_PAIEMENT[0])

    with st.container(key="cpt_card"):
        # ---- Choix de la classe + recherche dynamique de l'élève ----
        c_classe, c_eleve = st.columns([1, 2.2], gap="medium")
        with c_classe:
            classe_f = st.selectbox(
                "Classe", ["Toutes les classes"] + list(classes), key="cpt_classe_f", on_change=_reset_eleve,
            )

        df_f = df_eleves if classe_f == "Toutes les classes" else df_eleves[df_eleves["classe"] == classe_f]
        df_f = df_f.sort_values(["nom", "prenom"])

        options = {}
        for _, r in df_f.iterrows():
            etiquette = f"{r['nom']} {r['prenom']} — {r['classe']}"
            if etiquette in options:
                etiquette = f"{etiquette} (#{r['id']})"
            options[etiquette] = r

        with c_eleve:
            choix = st.selectbox(
                "Élève (tapez quelques lettres : la liste se filtre au fur et à mesure)",
                list(options.keys()), index=None, placeholder="Tapez le nom de l'élève…", key="cpt_eleve_sel",
            )

        if not options:
            st.markdown('<div class="cpt-vide">Aucun élève dans cette classe.</div>', unsafe_allow_html=True)
            return
        if choix is None:
            st.markdown(
                f'<div class="cpt-vide">{len(options)} élève(s) dans la liste. Choisissez une classe pour réduire la liste, '
                'puis tapez le nom : la situation de paiement et le formulaire de saisie apparaîtront ici.</div>',
                unsafe_allow_html=True,
            )
            return

        eleve = options[choix]
        eleve_id = str(eleve["id"])
        classe_eleve = eleve["classe"]

        # Aucun montant n'est supposé : l'administration doit d'abord définir ceux de la classe
        if not _classe_configuree(tarifs, classe_eleve):
            st.markdown(_html_alerte_montants(classe_eleve), unsafe_allow_html=True)
            return

        # ---- Situation de l'élève ----
        sit = _situation_eleve(eleve_id, classe_eleve, paye, tarifs)
        st.markdown(_html_fiche_eleve(eleve, sit), unsafe_allow_html=True)

        libres = [i for i, m in enumerate(sit["par_mois"]) if m["reste"] > 0]
        idx = st.session_state.get("cpt_mois")
        if st.session_state.get("cpt_mois_eleve") != eleve_id:
            idx = None
        if idx is None or sit["par_mois"][idx]["reste"] <= 0:
            idx = libres[0] if libres else None
        st.session_state["cpt_mois"] = idx
        st.session_state["cpt_mois_eleve"] = eleve_id

        # ---- Mois concerné ----
        st.markdown('<div class="cpt-lbl" style="margin-top:.8rem">Mois concerné</div>', unsafe_allow_html=True)
        cols_mois = st.columns(len(MOIS_MENSUALITES), gap="small")
        for i, pm in enumerate(sit["par_mois"]):
            mois = pm["mois"]
            partiel = pm["verse"] > 0 and pm["reste"] > 0
            with cols_mois[i]:
                if pm["reste"] <= 0:
                    st.markdown(f'<div class="cpt-mois-paye"><b>{mois}</b><span>Payé</span></div>', unsafe_allow_html=True)
                else:
                    etat = "sel" if i == idx else ("part" if partiel else "free")
                    st.button(
                        f"◐ {mois}" if partiel else mois, key=f"cpt_mois_{etat}_{i}", use_container_width=True,
                        on_click=_choisir_mois, args=(i,),
                    )
        st.markdown(
            '<div class="cpt-legende"><span><i style="background:#2F6B5C"></i>Payé</span>'
            '<span><i style="background:#8A6A1F"></i>◐ Paiement partiel</span>'
            '<span><i style="background:#3D3A35"></i>À payer</span>'
            '<span><i style="background:#C8323F"></i>Sélectionné</span></div>',
            unsafe_allow_html=True,
        )

        if idx is None:
            st.success("✅ Toutes les mensualités de cet élève sont soldées.")
            return

        pm = sit["par_mois"][idx]
        mois_choisi = pm["mois"]
        st.markdown(
            f'<div class="cpt-mois-detail">{mois_choisi} : dû <b>{_n(pm["du"])} FCFA</b> · déjà versé '
            f'<b>{_n(pm["verse"])} FCFA</b> · reste <b class="rouge">{_n(pm["reste"])} FCFA</b></div>',
            unsafe_allow_html=True,
        )

        # Le montant proposé = ce qu'il reste à payer pour le mois (modifiable)
        ctx = (eleve_id, idx, int(pm["reste"]))
        if st.session_state.get("cpt_montant_ctx") != ctx:
            st.session_state["cpt_montant"] = int(pm["reste"])
            st.session_state["cpt_montant_ctx"] = ctx

        # ---- Montant / Date / Mode ----
        c_montant, c_date, c_mode = st.columns([1, 1, 2.4], gap="medium")
        with c_montant:
            montant = st.number_input(
                "Montant versé (FCFA)", min_value=0, max_value=int(pm["reste"]), step=500, key="cpt_montant",
                help="Maximum : le reste à payer du mois. Un versement partiel est possible.",
            )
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
            reste_mois_apres = max(0.0, pm["reste"] - float(montant))
            st.markdown(
                f'<div class="cpt-reste-note">Reste pour {mois_choisi} après ce paiement : <b>{_n(reste_mois_apres)} FCFA</b></div>',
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
                "classe": classe_eleve,
                "annee_scolaire": annee_scolaire,
                "trimestre": trimestre,
                "mois": mois_choisi,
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
# ONGLET 2 : JOURNAL DES PAIEMENTS
# ==========================================
def _onglet_journal(paiements_annee, classes, annee_scolaire):
    st.subheader("Journal des paiements")
    if not paiements_annee:
        st.info("Aucun paiement enregistré pour cette année scolaire.")
        return

    df_j = pd.DataFrame(paiements_annee)
    c1, c2, c3 = st.columns(3, gap="medium")
    with c1:
        f_classe = st.selectbox("Classe", ["Toutes les classes"] + list(classes), key="jr_classe")
    with c2:
        f_mois = st.selectbox("Mois", ["Tous les mois"] + MOIS_MENSUALITES, key="jr_mois")
    with c3:
        f_nom = st.text_input("Nom, prénom ou N° reçu (Entrée pour filtrer)", key="jr_nom").strip().lower()

    if f_classe != "Toutes les classes":
        df_j = df_j[df_j["classe"] == f_classe]
    if f_mois != "Tous les mois":
        df_j = df_j[df_j["mois"] == f_mois]
    if f_nom:
        masque = (
            df_j["nom"].astype(str).str.lower().str.contains(f_nom, na=False)
            | df_j["prenom"].astype(str).str.lower().str.contains(f_nom, na=False)
            | df_j["numero_recu"].astype(str).str.lower().str.contains(f_nom, na=False)
        )
        df_j = df_j[masque]

    m1, m2 = st.columns(2)
    m1.metric("Total encaissé", formater_fcfa(float(df_j["montant"].astype(float).sum()) if not df_j.empty else 0))
    m2.metric("Nombre de paiements", len(df_j))

    if df_j.empty:
        st.info("Aucun paiement pour ces critères.")
        return
    df_aff = df_j[["date_paiement", "numero_recu", "nom", "prenom", "classe", "mois", "montant", "mode_paiement"]].rename(columns={
        "date_paiement": "Date", "numero_recu": "N° reçu", "nom": "Nom", "prenom": "Prénom",
        "classe": "Classe", "mois": "Mois", "montant": "Montant (FCFA)", "mode_paiement": "Mode",
    })
    st.dataframe(df_aff, use_container_width=True, hide_index=True)
    st.download_button(
        "Exporter le journal (CSV)",
        data=df_aff.to_csv(index=False).encode("utf-8-sig"),
        file_name=f"journal_paiements_{annee_scolaire}.csv",
        mime="text/csv",
        key="jr_csv",
    )


# ==========================================
# ONGLET 3 : SITUATION PAR CLASSE
# ==========================================
STYLES_CELLULES = {
    "ok": "background-color:#173B34;color:#8FE0C4",
    "part": "background-color:#4A3A16;color:#F5C46B",
    "non": "background-color:#4A1E24;color:#FFB3BA",
    "na": "",
}
STYLE_STATUT = {"Soldé": STYLES_CELLULES["ok"], "Partiel": STYLES_CELLULES["part"], "Impayé": STYLES_CELLULES["non"]}
FILTRES_STATUT = [
    "Tous les élèves",
    "N'ont pas payé (impayés + partiels)",
    "Impayés (rien versé)",
    "Partiels",
    "Soldés",
]


def _onglet_situation(df_eleves, classes, paye, tarifs):
    st.subheader("Situation par classe")
    if df_eleves.empty:
        st.info("Aucun élève enregistré.")
        return

    c1, c2, c3 = st.columns([1, 1, 1.4], gap="medium")
    with c1:
        classe = st.selectbox("Classe", list(classes), key="sit_classe")
    with c2:
        mois_sel = st.selectbox("Mois", [TOUS_LES_MOIS] + MOIS_MENSUALITES, key="sit_mois")
        cumul = False
        if mois_sel != TOUS_LES_MOIS:
            cumul = st.checkbox("Cumul depuis octobre jusqu'à ce mois", key="sit_cumul")
    with c3:
        filtre = st.selectbox("Afficher", FILTRES_STATUT, key="sit_filtre")

    if not _classe_configuree(tarifs, classe):
        st.markdown(_html_alerte_montants(classe), unsafe_allow_html=True)
        return

    if mois_sel == TOUS_LES_MOIS:
        mois_cons = MOIS_MENSUALITES
    elif cumul:
        mois_cons = MOIS_MENSUALITES[: MOIS_MENSUALITES.index(mois_sel) + 1]
    else:
        mois_cons = [mois_sel]

    df_c = df_eleves[df_eleves["classe"] == classe].sort_values(["nom", "prenom"])
    if df_c.empty:
        st.info(f"Aucun élève inscrit en {classe}.")
        return

    lignes, etats, lignes_csv = [], [], []
    for _, r in df_c.iterrows():
        sit = _situation_eleve(r["id"], classe, paye, tarifs, mois_cons)
        statut = _statut(sit)
        ligne, etat = {"Nom": r["nom"], "Prénom": r["prenom"]}, {}
        ligne_csv = {"Nom": r["nom"], "Prénom": r["prenom"]}
        for pm in sit["par_mois"]:
            m = pm["mois"]
            if pm["du"] <= 0:
                ligne[m], etat[m] = "—", "na"
            elif pm["reste"] <= 0:
                ligne[m], etat[m] = f"✓ {_n(pm['verse'])}", "ok"
            elif pm["verse"] > 0:
                ligne[m], etat[m] = f"{_n(pm['verse'])} / {_n(pm['du'])}", "part"
            else:
                ligne[m], etat[m] = "—", "non"
            ligne_csv[m] = int(pm["verse"])
        reglés = f"{sit['soldes']}/{len(mois_cons)}"
        ligne.update({"Mois réglés": reglés, "Dû": _n(sit["du"]), "Versé": _n(sit["verse"]), "Reste": _n(sit["reste"]), "Statut": statut})
        ligne_csv.update({"Mois réglés": reglés, "Dû": int(sit["du"]), "Versé": int(sit["verse"]), "Reste": int(sit["reste"]), "Statut": statut})
        lignes.append(ligne)
        etats.append(etat)
        lignes_csv.append(ligne_csv)

    df_tab = pd.DataFrame(lignes)
    df_etat = pd.DataFrame(etats)
    df_csv = pd.DataFrame(lignes_csv)

    # ---- Indicateurs de la classe (avant filtre d'affichage) ----
    total_du = sum(float(x["Dû"]) for x in lignes_csv)
    total_verse = sum(float(x["Versé"]) for x in lignes_csv)
    total_reste = sum(float(x["Reste"]) for x in lignes_csv)
    taux = (total_verse / total_du * 100) if total_du else 0.0
    nb = df_tab["Statut"].value_counts()

    libelle_periode = mois_sel if not cumul else f"octobre → {mois_sel}"
    st.caption(f"Période analysée : **{libelle_periode}** · Classe : **{classe}** · {len(df_c)} élève(s)")

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Attendu", formater_fcfa(total_du))
    k2.metric("Encaissé", formater_fcfa(total_verse))
    k3.metric("Reste à encaisser", formater_fcfa(total_reste))
    k4.metric("Taux de recouvrement", f"{taux:.1f} %")
    k5, k6, k7 = st.columns(3)
    k5.metric("Soldés", int(nb.get("Soldé", 0)))
    k6.metric("Paiements partiels", int(nb.get("Partiel", 0)))
    k7.metric("Impayés (rien versé)", int(nb.get("Impayé", 0)))

    # ---- Filtre ----
    if filtre == FILTRES_STATUT[1]:
        masque = df_tab["Statut"].isin(["Impayé", "Partiel"])
    elif filtre == FILTRES_STATUT[2]:
        masque = df_tab["Statut"] == "Impayé"
    elif filtre == FILTRES_STATUT[3]:
        masque = df_tab["Statut"] == "Partiel"
    elif filtre == FILTRES_STATUT[4]:
        masque = df_tab["Statut"] == "Soldé"
    else:
        masque = pd.Series(True, index=df_tab.index)

    df_vue = df_tab[masque]
    st.markdown(f"**{len(df_vue)}** élève(s) affiché(s) sur {len(df_tab)}")
    if df_vue.empty:
        st.info("Aucun élève ne correspond à ce filtre.")
        return

    css = pd.DataFrame("", index=df_vue.index, columns=df_vue.columns)
    for m in mois_cons:
        css[m] = df_etat.loc[df_vue.index, m].map(STYLES_CELLULES)
    css["Statut"] = df_vue["Statut"].map(STYLE_STATUT)
    st.dataframe(df_vue.style.apply(lambda _: css, axis=None), use_container_width=True, hide_index=True)

    st.download_button(
        "Télécharger cette liste (CSV)",
        data=df_csv[masque].to_csv(index=False).encode("utf-8-sig"),
        file_name=f"situation_{classe.replace(' ', '_')}.csv",
        mime="text/csv",
        key="sit_csv",
    )

    # ---- Vue d'ensemble de tous les niveaux ----
    with st.expander("Voir toutes les classes"):
        resume = []
        for c in classes:
            df_cl = df_eleves[df_eleves["classe"] == c]
            if not _classe_configuree(tarifs, c):
                resume.append({
                    "Classe": c, "Effectif": len(df_cl), "Attendu": None, "Encaissé": None,
                    "Reste": None, "Recouvrement (%)": None, "Montants": "À définir",
                })
                continue
            du = ver = reste = 0.0
            for _, r in df_cl.iterrows():
                s = _situation_eleve(r["id"], c, paye, tarifs)
                du += s["du"]
                ver += s["verse"]
                reste += s["reste"]
            resume.append({
                "Classe": c, "Effectif": len(df_cl), "Attendu": int(du), "Encaissé": int(ver),
                "Reste": int(reste), "Recouvrement (%)": round(ver / du * 100, 1) if du else 0.0,
                "Montants": "Défini",
            })
        st.dataframe(pd.DataFrame(resume), use_container_width=True, hide_index=True)


# ==========================================
# ONGLET 4 : MONTANTS À PAYER PAR CLASSE (définis par l'administration)
# ==========================================
def _remplir_uniforme(classe: str):
    """Pré-remplit les 9 mois de la classe avec un même montant (avant enregistrement)."""
    montant = int(st.session_state.get("tar_uniforme", 0) or 0)
    st.session_state["tar_prefill"] = (classe, montant)
    st.session_state["tar_version"] = st.session_state.get("tar_version", 0) + 1


def _style_etat_montants(colonne):
    styles = {"Défini": STYLES_CELLULES["ok"], "À définir": STYLES_CELLULES["part"]}
    return [styles.get(v, "") for v in colonne]


def _onglet_tarifs(supabase, classes, annee_scolaire, tarifs, tarifs_ok):
    st.subheader("Montants à payer par classe")

    message = st.session_state.pop("tar_flash", None)
    if message:
        st.success(message)

    st.caption(
        "L'administration fixe ici ce que chaque élève d'une classe doit payer chaque mois. "
        "Tant que les montants d'une classe ne sont pas définis, aucun paiement ne peut être encaissé pour cette classe. "
        "Reste à payer = montant dû − déjà versé."
    )
    if not tarifs_ok:
        st.warning(
            "La table `tarifs_mensualites` est introuvable dans Supabase. Exécutez ce script une seule fois "
            "dans Supabase → SQL Editor, puis rechargez la page :"
        )
        st.code(SQL_TARIFS, language="sql")

    # ---- Vue d'ensemble : quelles classes sont configurées ----
    resume = []
    for c in classes:
        t = tarifs.get(c)
        if t:
            valeurs = [int(t.get(m, 0)) for m in MOIS_MENSUALITES]
            uniforme = len(set(valeurs)) == 1
            resume.append({
                "Classe": c,
                "Montant par mois": f"{_n(valeurs[0])} FCFA" if uniforme else "Variable selon les mois",
                "Total annuel": f"{_n(sum(valeurs))} FCFA",
                "État": "Défini",
            })
        else:
            resume.append({"Classe": c, "Montant par mois": "—", "Total annuel": "—", "État": "À définir"})
    df_res = pd.DataFrame(resume)
    st.dataframe(df_res.style.apply(_style_etat_montants, subset=["État"]), use_container_width=True, hide_index=True)

    # ---- Définir / modifier ----
    st.markdown("#### Définir ou modifier les montants")
    classe = st.selectbox("Classe à configurer", list(classes), key="tar_classe")
    version = st.session_state.get("tar_version", 0)

    prefill = st.session_state.get("tar_prefill")
    if prefill and prefill[0] == classe:
        valeurs = [prefill[1]] * len(MOIS_MENSUALITES)
    else:
        valeurs = [int(_tarif(tarifs, classe, m)) for m in MOIS_MENSUALITES]

    c_unif, c_btn = st.columns([2, 1], gap="medium")
    with c_unif:
        st.number_input("Même montant pour les 9 mois (FCFA) : raccourci", min_value=0, step=500, key="tar_uniforme")
    with c_btn:
        st.markdown('<div style="height:1.9rem"></div>', unsafe_allow_html=True)
        st.button("Remplir les 9 mois", key="tar_fill", on_click=_remplir_uniforme, args=(classe,), use_container_width=True)

    df_base = pd.DataFrame({"Mois": MOIS_MENSUALITES, "Montant dû (FCFA)": valeurs})
    edite = st.data_editor(
        df_base, key=f"tar_ed_{classe}_{version}", hide_index=True, use_container_width=True,
        disabled=["Mois"],
        column_config={"Montant dû (FCFA)": st.column_config.NumberColumn(min_value=0, step=500, format="%d")},
    )
    montants = [int(0 if pd.isna(v) else v) for v in pd.to_numeric(edite["Montant dû (FCFA)"], errors="coerce")]
    st.caption(f"Total annuel pour {classe} : **{_n(sum(montants))} FCFA**")

    # ---- Appliquer aussi à d'autres classes ----
    autres = [c for c in classes if c != classe]
    toutes = st.checkbox("Appliquer aussi à toutes les autres classes", key="tar_toutes")
    cibles_sup = st.multiselect(
        "Ou appliquer aussi à ces classes (par exemple 7-ème, 8-ème et 9-ème qui paient le même montant)",
        autres, key="tar_autres", disabled=toutes,
    )

    st.caption(
        "Modifier un montant recalcule les restes à payer. Les reçus déjà émis et les paiements enregistrés ne changent pas."
    )
    if st.button("Enregistrer les montants", type="primary", key="tar_save"):
        if sum(montants) <= 0:
            st.error("Saisissez au moins un montant supérieur à 0.")
            return
        cibles = [classe] + (autres if toutes else cibles_sup)
        lignes = [
            {"annee_scolaire": annee_scolaire, "classe": c, "mois": m, "montant": montant}
            for c in cibles
            for m, montant in zip(MOIS_MENSUALITES, montants)
        ]
        try:
            supabase.table("tarifs_mensualites").upsert(lignes, on_conflict="annee_scolaire,classe,mois").execute()
        except Exception as e:
            st.error(f"❌ Échec de l'enregistrement des montants : {e}")
            return
        st.session_state.pop("tar_prefill", None)
        st.session_state["tar_version"] = version + 1
        st.session_state["tar_flash"] = "Montants enregistrés pour : " + ", ".join(cibles) + "."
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
    logo_path: str = None,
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

        tab_enc, tab_sit, tab_jour, tab_tar = st.tabs([
            "Encaisser une mensualité",
            "Situation par classe",
            "Journal des paiements",
            "Montants par classe",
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

        tarifs, tarifs_ok = _charger_tarifs(supabase, annee_scolaire)
        paye = _paye_par_mois(paiements_annee)

        with tab_enc:
            recu_actif = st.session_state.get("recu_paiement_actif")
            if recu_actif:
                _ecran_recu(recu_actif, paye, tarifs, couleur_marine, couleur_or, logo_path)
            else:
                _ecran_encaissement(supabase, df_eleves, classes, paye, tarifs, annee_scolaire, trimestre, utilisateur)

        with tab_jour:
            _onglet_journal(paiements_annee, classes, annee_scolaire)

        with tab_sit:
            _onglet_situation(df_eleves, classes, paye, tarifs)

        with tab_tar:
            _onglet_tarifs(supabase, classes, annee_scolaire, tarifs, tarifs_ok)
