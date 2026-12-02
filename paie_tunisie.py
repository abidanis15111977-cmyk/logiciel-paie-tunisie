import sqlite3
from datetime import date
import pandas as pd
import streamlit as st
from fpdf import FPDF

DB_FILE = "paie_tunisie.db"

# --- BASE DE DONNÉES ---
def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS employes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            matricule TEXT UNIQUE,
            nom TEXT,
            poste TEXT,
            salaire_base REAL,
            chef_famille INTEGER DEFAULT 0,
            nb_enfants INTEGER DEFAULT 0
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS fiches_paie (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            employe_id INTEGER,
            mois TEXT,
            primes REAL,
            jours_absence INTEGER,
            jours_conges INTEGER,
            brut REAL,
            cnss REAL,
            irpp REAL,
            css REAL,
            net REAL,
            FOREIGN KEY(employe_id) REFERENCES employes(id)
        )
    """)
    conn.commit()
    conn.close()

# --- CALCULS PAIE TUNISIE (INDICATIFS) ---
def calculer_irpp_annuel(revenu_imposable_annuel: float) -> float:
    """Barème progressif IRPP Tunisie (tranches indicatives)."""
    if revenu_imposable_annuel <= 5000:
        return 0.0
    impot = 0.0
    tranches = [
        (5000, 20000, 0.26),
        (20000, 30000, 0.28),
        (30000, 50000, 0.32),
        (50000, float("inf"), 0.35),
    ]
    for bas, haut, taux in tranches:
        if revenu_imposable_annuel > bas:
            montant_tranche = min(revenu_imposable_annuel, haut) - bas
            impot += montant_tranche * taux
    return impot

def calculer_paie(salaire_base, primes, jours_absence, chef_famille, nb_enfants):
    # Retenue pour absences non payées (base 26 jours ouvrables)
    retenue_absence = round((salaire_base / 26.0) * jours_absence, 3)
    brut = round(max(0.0, salaire_base - retenue_absence + primes), 3)

    # CNSS salariale (9.18%)
    cnss = round(brut * 0.0918, 3)
    salaire_imposable_mensuel = brut - cnss

    # Annualisation & abattements (10% frais pro plafonnés à 2000 DT/an + famille)
    revenu_annuel = salaire_imposable_mensuel * 12
    frais_pro = min(revenu_annuel * 0.10, 2000.0)
    deduction_famille = (300.0 if chef_famille else 0.0) + (nb_enfants * 100.0)
    revenu_net_imposable = max(0.0, revenu_annuel - frais_pro - deduction_famille)

    # IRPP & CSS (0.5% sur revenu imposable)
    irpp_annuel = calculer_irpp_annuel(revenu_net_imposable)
    css_annuelle = revenu_net_imposable * 0.005

    irpp = round(irpp_annuel / 12.0, 3)
    css = round(css_annuelle / 12.0, 3)
    net = round(brut - cnss - irpp - css, 3)

    return {
        "retenue_absence": retenue_absence,
        "brut": brut,
        "cnss": cnss,
        "irpp": irpp,
        "css": css,
        "net": net,
    }

# --- GÉNÉRATION PDF ---
def generer_pdf(emp, mois, primes, jours_absence, jours_conges, calc) -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, f"BULLETIN DE PAIE - {mois}", ln=True, align="C")
    pdf.ln(5)

    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 8, f"Matricule : {emp['matricule']}   |   Nom : {emp['nom']}", ln=True)
    pdf.cell(0, 8, f"Poste : {emp['poste']}   |   Date d'edition : {date.today()}", ln=True)
    pdf.cell(0, 8, f"Conges pris ce mois : {jours_conges} j   |   Absences non payees : {jours_absence} j", ln=True)
    pdf.ln(5)

    lignes = [
        ("Salaire de base", f"{emp['salaire_base']:.3f} TND"),
        ("Primes & indemnites", f"+ {primes:.3f} TND"),
        ("Retenue absences", f"- {calc['retenue_absence']:.3f} TND"),
        ("SALAIRE BRUT", f"{calc['brut']:.3f} TND"),
        ("Cotisation CNSS (9.18%)", f"- {calc['cnss']:.3f} TND"),
        ("Retenue IRPP", f"- {calc['irpp']:.3f} TND"),
        ("Contribution CSS (0.5%)", f"- {calc['css']:.3f} TND"),
        ("NET A PAYER", f"{calc['net']:.3f} TND"),
    ]

    for libelle, valeur in lignes:
        is_total = libelle in ("SALAIRE BRUT", "NET A PAYER")
        pdf.set_font("Helvetica", "B" if is_total else "", 11)
        pdf.cell(120, 9, libelle, border=1)
        pdf.cell(60, 9, valeur, border=1, ln=True, align="R")

    return bytes(pdf.output())

# --- INTERFACE WEB ---
init_db()
st.set_page_config(page_title="Gestion Paie Tunisie", layout="centered")
st.title("Logiciel de Paie (Tunisie)")

onglet1, onglet2, onglet3 = st.tabs(["Employés", "Générer une fiche", "Historique"])

with onglet1:
    st.subheader("Ajouter un employé")
    with st.form("ajout_emp"):
        matricule = st.text_input("Matricule (ex: EMP01)")
        nom = st.text_input("Nom et prénom")
        poste = st.text_input("Poste")
        salaire_base = st.number_input("Salaire de base (TND)", min_value=0.0, step=50.0, value=1200.0)
        chef_famille = st.checkbox("Chef de famille")
        nb_enfants = st.number_input("Nombre d'enfants à charge", min_value=0, max_value=10, step=1)
        if st.form_submit_button("Enregistrer"):
            conn = sqlite3.connect(DB_FILE)
            try:
                conn.execute(
                    "INSERT INTO employes (matricule, nom, poste, salaire_base, chef_famille, nb_enfants) VALUES (?, ?, ?, ?, ?, ?)",
                    (matricule, nom, poste, salaire_base, int(chef_famille), nb_enfants),
                )
                conn.commit()
                st.success("Employé ajouté.")
            except sqlite3.IntegrityError:
                st.error("Ce matricule existe déjà.")
            finally:
                conn.close()

    conn = sqlite3.connect(DB_FILE)
    df_emp = pd.read_sql_query("SELECT matricule, nom, poste, salaire_base, chef_famille, nb_enfants FROM employes", conn)
    conn.close()
    st.dataframe(df_emp, use_container_width=True)

with onglet2:
    conn = sqlite3.connect(DB_FILE)
    employes = pd.read_sql_query("SELECT * FROM employes", conn)
    conn.close()

    if employes.empty:
        st.info("Ajoutez d'abord un employé dans le premier onglet.")
    else:
        choix = st.selectbox("Sélectionner l'employé", employes["nom"])
        emp = employes[employes["nom"] == choix].iloc[0]
        mois = st.text_input("Mois concerné", value=date.today().strftime("%Y-%m"))
        primes = st.number_input("Primes (TND)", min_value=0.0, step=10.0)
        jours_conges = st.number_input("Jours de congés payés pris", min_value=0, max_value=30, step=1)
        jours_absence = st.number_input("Jours d'absence non payés", min_value=0, max_value=30, step=1)

        calc = calculer_paie(emp["salaire_base"], primes, jours_absence, bool(emp["chef_famille"]), int(emp["nb_enfants"]))
        st.metric("Salaire Net à Payer", f"{calc['net']:.3f} TND")

        if st.button("Valider et préparer le PDF"):
            conn = sqlite3.connect(DB_FILE)
            conn.execute(
                """INSERT INTO fiches_paie
                   (employe_id, mois, primes, jours_absence, jours_conges, brut, cnss, irpp, css, net)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (int(emp["id"]), mois, primes, jours_absence, jours_conges, calc["brut"], calc["cnss"], calc["irpp"], calc["css"], calc["net"]),
            )
            conn.commit()
            conn.close()

            pdf_bytes = generer_pdf(emp, mois, primes, jours_absence, jours_conges, calc)
            st.download_button(
                label="Télécharger la fiche de paie (PDF)",
                data=pdf_bytes,
                file_name=f"paie_{emp['matricule']}_{mois}.pdf",
                mime="application/pdf",
            )

with onglet3:
    conn = sqlite3.connect(DB_FILE)
    df_hist = pd.read_sql_query("""
        SELECT e.matricule, e.nom, f.mois, f.jours_conges, f.jours_absence, f.brut, f.cnss, f.irpp, f.css, f.net
        FROM fiches_paie f JOIN employes e ON f.employe_id = e.id
        ORDER BY f.id DESC
    """, conn)
    conn.close()
    st.dataframe(df_hist, use_container_width=True)
