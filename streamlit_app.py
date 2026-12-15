import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.figure_factory as ff
import plotly.graph_objects as go
import numpy as np
import base64
import os
import io
import re
from datetime import datetime
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload
import json
from openpyxl import load_workbook  # Added for parsing
from auth import show_login_page

if show_login_page():
    st.set_page_config(layout="wide", page_title="Student Performance Analysis Dashboard")

    # ---- Google Drive Setup ----
    @st.cache_resource
    def initialize_drive_service():
        """Initialize Google Drive service using service account credentials"""
        try:
            credentials_info = st.secrets["google_service_account"]
            credentials = Credentials.from_service_account_info(
                credentials_info,
                scopes=['https://www.googleapis.com/auth/drive.readonly']
            )
            service = build('drive', 'v3', credentials=credentials)
            return service
        except Exception as e:
            st.error(f"Failed to initialize Google Drive service: {str(e)}")
            return None

    @st.cache_data(ttl=3600)  # Cache for 1 hour
    def download_file_from_drive(_service, file_id, file_name):
        """Download file from Google Drive and return as bytes"""
        try:
            request = _service.files().get_media(fileId=file_id)
            file_io = io.BytesIO()
            downloader = MediaIoBaseDownload(file_io, request)
            done = False
            while done is False:
                status, done = downloader.next_chunk()
            file_io.seek(0)
            return file_io.getvalue()
        except Exception as e:
            st.error(f"Error downloading {file_name}: {str(e)}")
            return None

    @st.cache_data(ttl=3600)  # Cache for 1 hour
    def load_excel_from_drive(_service, file_id, file_name):
        """Load Excel file from Google Drive into pandas DataFrame"""
        file_content = download_file_from_drive(_service, file_id, file_name)
        if file_content:
            return pd.read_excel(io.BytesIO(file_content), sheet_name=None, engine='openpyxl')
        return None

    @st.cache_data(ttl=3600)  # Cache for 1 hour
    def load_google_sheet_from_drive(_service, file_id, file_name):
        """Load Google Sheets file from Google Drive into pandas DataFrame"""
        request = _service.files().export_media(
            fileId=file_id,
            mimeType="text/csv"
        )
        file_content = request.execute()
        if file_content:
            return pd.read_csv(io.BytesIO(file_content))
        return None

    @st.cache_data(ttl=3600)  # Cache for 1 hour
    def load_image_from_drive(_service, file_id, file_name):
        """Load image file from Google Drive and convert to base64"""
        file_content = download_file_from_drive(_service, file_id, file_name)
        if file_content:
            return base64.b64encode(file_content).decode()
        return None

    @st.cache_data(ttl=3600)
    def load_workbook_from_drive(_service, file_id, file_name):

        file_content = download_file_from_drive(
            _service,
            file_id,
            file_name
        )

        if not file_content:
            return None

        wb = load_workbook(
            filename=io.BytesIO(file_content),
            data_only=True
        )


        return wb

    # ---- Custom CSS ----
    st.markdown("""
        <style>
        .metric-header {
            background-color: #87cefa;
            color: black;
            text-align: center;
            font-weight: bold;
            font-size: 0.9em;
            border-radius: 5px 5px 0 0;
            padding: 4px 0 4px 0;
            margin-bottom: 0px;
        }
        .metric-card {
            background: white;
            border-radius: 0 0 5px 5px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.04);
            padding: 6px 0 3px 0;
            margin-bottom: 8px;
            text-align: center;
        }
        .metric-value {
            font-size: 1.5em;
            font-weight: 600;
            color: #222;
        }
        .metric-label {
            font-size: 0.8em;
            color: #666;
        }
        .block-container {
            padding-top: 1rem;
            padding-bottom: 0rem;
        }
        .main-header {
            position: sticky;
            top: 0;
            z-index: 999;
            background-color: white;
            padding: 10px 0;
            margin-bottom: 20px;
        }
        </style>
    """, unsafe_allow_html=True)


    # ==========================================
    # ---- NEW: Tertiary Parsing Functions -----
    # ==========================================

    def parse_excel_blocks_with_empty_rows(ws):
        rows = list(ws.iter_rows(values_only=True))
        results = []

        # STEP 1: detect YEAR blocks
        header_row = None
        for r in rows:
            if r and any(isinstance(v, str) and "YEAR" in v.upper() for v in r):
                header_row = r
                break

        if not header_row:
            return pd.DataFrame()

        block_starts = []
        for i, v in enumerate(header_row):
            if isinstance(v, str) and "YEAR" in v.upper():
                block_starts.append((i, v.strip()))

        block_width = 3  # fixed 3-column structure

        # STEP 2: process each YEAR block
        for start_col, year in block_starts:
            current_semester = None
            table_started = False
            row_found_in_table = False

            for r in rows:
                if not r or start_col >= len(r):
                    continue

                cell = r[start_col] if start_col < len(r) else None

                # SEMESTER
                if isinstance(cell, str) and "SEMESTER" in cell.upper():
                    if table_started and not row_found_in_table:
                        results.append({
                            "Year": year,
                            "Semester": current_semester,
                            "Code": None,
                            "Unit Name": None,
                            "Grade": None
                        })
                    current_semester = cell.strip()
                    table_started = False
                    row_found_in_table = False
                    continue

                # HEADER
                if cell == "CODE":
                    table_started = True
                    row_found_in_table = False
                    continue

                # SKIP IF NOT IN TABLE
                if not table_started:
                    continue

                # EMPTY ROW
                if all(r[c] is None or str(r[c]).strip() == "" for c in range(start_col, min(start_col + block_width, len(r)))):
                    continue

                # EXTRACT
                code = r[start_col]
                unit = r[start_col + 1] if start_col + 1 < len(r) else None
                grade = r[start_col + 2] if start_col + 2 < len(r) else None

                if isinstance(unit, str) and unit.strip():
                    results.append({
                        "Year": year,
                        "Semester": current_semester,
                        "Code": code,
                        "Unit Name": unit,
                        "Grade": grade
                    })
                    row_found_in_table = True

            # flush last semester block
            if table_started and not row_found_in_table:
                results.append({
                    "Year": year,
                    "Semester": current_semester,
                    "Code": None,
                    "Unit Name": None,
                    "Grade": None
                })

        return pd.DataFrame(results)

    def process_multiple_sheets(_service, file_id, file_name):

        wb = load_workbook_from_drive(_service, file_id, file_name)

        if wb is None:
            return pd.DataFrame()

        ws1 = wb['Tertiary Student List']
        data = list(ws1.values)
        df_temp = pd.DataFrame(data[1:], columns=data[0])
        df_temp = df_temp[['Name', 'School', 'Course', 'Specialization', 'Student Status']]

        remove_vals = ['Tertiary Student List', 'Template']
        sheet_list = [x for x in list(wb.sheetnames) if x not in remove_vals]

        all_dfs = []

        for sheet in sheet_list:
            ws = wb[sheet]


            df = parse_excel_blocks_with_empty_rows(ws)

            if not df.empty:
                df["Student_Name"] = sheet  # add sheet name as student

                # Step 0: Normalize to uppercase (Added missing .str. to avoid SyntaxError)
                df['Grade'] = df['Grade'].str.strip().str.upper()
                df['Grade'] = df['Grade'].fillna('MISSING')  # Mark missing grades explicitly

                # Step 1: Create result column
                df['Result'] = df['Grade'].apply(lambda x: 'FAIL' if x in ['E', 'F', 'FAIL']
                                                 else 'MISSING' if x in ['MISSING']
                                                 else 'SPECIAL' if x in ['SPECIAL']
                                                        else 'PASS')

                # Step 2: Replace PASS/FAIL in Grade with "NOT AVAILABLE"
                df.loc[df['Grade'].isin(['PASS', 'FAIL','MISSING', 'SPECIAL']), 'Grade'] = 'NOT AVAILABLE'

                all_dfs.append(df)

        if all_dfs:
            final_df = pd.concat(all_dfs, ignore_index=True)
        else:
            final_df = pd.DataFrame()

        tertiary_df = final_df.merge(df_temp, left_on='Student_Name', right_on='Name', how='left').drop(columns=['Name'])
        tertiary_df = tertiary_df[['Student_Name', 'School', 'Course', 'Specialization', 'Student Status', 'Year', 'Semester', 'Code', 'Unit Name', 'Grade', 'Result']]


        return tertiary_df


    # ---- Load Data from Google Drive ----
    @st.cache_data(ttl=3600)
    def load_data():
        """Load all data from Google Drive and local files"""
        service = initialize_drive_service()
        if not service:
            st.error("Cannot connect to Google Drive. Please check your service account configuration.")
            st.stop()

        try:
            # Get file IDs from secrets
            file_ids = st.secrets["google_drive_files"]

            # Load team result files (From Google Drive)
            files_and_teams = [
                (file_ids["team_kathy"], "Team Kathy"),
                (file_ids["team_kelly"], "Team Kelly"),
                (file_ids["team_lissette"], "Team Lissette"),
            ]

            dfs = []
            for file_id, team in files_and_teams:
                try:
                    all_sheets = load_excel_from_drive(service, file_id, f"{team} Results")
                    if all_sheets:
                        for sheet_name, df in all_sheets.items():
                            df["Team Name"] = team
                            # Replace NA, N/A, and similar values with "Not Appeared" across all columns
                            df = df.replace({
                                'NA': 'Not Appeared', 'N/A': 'Not Appeared', 'N.A': 'Not Appeared',
                                'n/a': 'Not Appeared', 'na': 'Not Appeared', 'n.a': 'Not Appeared',
                                'N.A.': 'Not Appeared', 'N/A/': 'Not Appeared'
                            })
                            dfs.append(df)
                    else:
                        st.warning(f"Could not load data for {team}")
                except Exception as e:
                    st.error(f"Error loading {team} data: {str(e)}")

            if not dfs:
                st.error("No team data could be loaded.")
                st.stop()

            df_main = pd.concat(dfs, ignore_index=True)

            # Load High School Data Sheet (From Google Drive)
            high_school_file_id = file_ids.get("high_school_data", "")
            high_school_unique_students = None
            if high_school_file_id:
                high_school_data = load_excel_from_drive(service, high_school_file_id, "High School Data")
                if high_school_data:
                    high_school_df = list(high_school_data.values())[0]
                    high_school_df = high_school_df.rename(columns={"Name": "Student"})
                    high_school_df = high_school_df.replace({
                        'NA': 'Not Appeared', 'N/A': 'Not Appeared', 'N.A': 'Not Appeared',
                        'n/a': 'Not Appeared', 'na': 'Not Appeared', 'n.a': 'Not Appeared',
                        'N.A.': 'Not Appeared', 'N/A/': 'Not Appeared'
                    })
                    high_school_unique_students = high_school_df["Student"].dropna().astype(str).str.strip().nunique()
                    df_main = df_main.merge(high_school_df, how="left", on="Student")
                else:
                    st.warning("Could not load High School Data Sheet")
            else:
                st.info("High School Data Sheet not configured - using team data only")

            # Load Dropout Data (From Google Drive)
            dropout_file_id = file_ids.get("dropout_data", "")
            dropout_df = None
            if dropout_file_id:
                dropout_excel = load_excel_from_drive(service, dropout_file_id, "Dropout Data")
                if dropout_excel:
                    sheet_name = list(dropout_excel.keys())[0]
                    dropout_df = dropout_excel[sheet_name]

            # ==========================================
            # ---- NEW: Load Tertiary Data LOCALLY -----
            # ==========================================

            # Ensure this matches the name of your raw unparsed file
            tertiary_file_id = file_ids.get("tertiary_data", "")

            tertiary_df = None
            if tertiary_file_id:
                try:
                    # 1. Parse the multiple sheets to get the main DF
                    tertiary_df = process_multiple_sheets(service, tertiary_file_id, "Tertiary Restults")

                    # 3. Rename 'Student_Name' to 'Student' to perfectly match Tab 5 code requirements
                    if "Student_Name" in tertiary_df.columns:
                        tertiary_df = tertiary_df.rename(columns={"Student_Name": "Student"})

                except Exception as e:
                    st.error(f"Error parsing theTertiary Excel file: {str(e)}")
            else:
                st.warning(f"Unable to load Tertiary data from drive. Please check the configurations.")

            # ==========================================
            # ---- Load student_contact_information -----
            # ==========================================

            # Ensure this matches the name of your raw unparsed file
            student_contact_file_id = file_ids.get("student_contact_information", "")

            student_contact_df = None
            if student_contact_file_id:
                try:
                    student_contact_df = load_google_sheet_from_drive(service, student_contact_file_id,"Student Contact Information")

                except Exception as e:
                    st.error(f"Error loading Student Contact Information Excel file: {str(e)}")
            else:
                st.warning(f"Unable to load Student Contact Information data from drive. Please check the configurations.")

            # Return all main dataframes
            return df_main, high_school_unique_students, dropout_df, tertiary_df, student_contact_df

        except Exception as e:
            st.error(f"Error loading data: {str(e)}")
            st.stop()

    # Function to load logo from local file
    def get_logo_base64():
        """Load logo from local file and convert to base64"""
        try:
            logo_path = "SAM Elimu Logo-white_edited.png"
            with open(logo_path, "rb") as img_file:
                return base64.b64encode(img_file.read()).decode()
        except Exception as e:
            # Return none silently if no logo found locally
            return None

    # Load data and logo
    with st.spinner("Loading data from Google Drive..."):
        df_main, high_school_unique_students, dropout_df, tertiary_df, student_contact_df = load_data()

    # Load logo from local file
    logo_base64 = get_logo_base64()

    # ---- Clean up duplicate columns after merge ----
    if "Form_x" in df_main.columns or "Form_y" in df_main.columns:
        df_main["Form"] = df_main.get("Form_x", pd.Series(dtype=object)).combine_first(df_main.get("Form_y", pd.Series(dtype=object)))
        df_main = df_main.drop(columns=[col for col in ["Form_x", "Form_y"] if col in df_main.columns])
    if "School_x" in df_main.columns or "School_y" in df_main.columns:
        df_main["School"] = df_main.get("School_x", pd.Series(dtype=object)).combine_first(df_main.get("School_y", pd.Series(dtype=object)))
        df_main = df_main.drop(columns=[col for col in ["School_x", "School_y"] if col in df_main.columns])

    # ---- Data Cleaning ----
    if "School" in df_main.columns and "Student" in df_main.columns:
        df_main = df_main[~(df_main["School"].isna() & df_main["Student"].isna())]
        df_main = df_main[~((df_main["School"].astype(str).str.strip() == "") & (df_main["Student"].astype(str).str.strip() == ""))]
    elif "Student" in df_main.columns:
        df_main = df_main[~(df_main["Student"].isna())]
        df_main = df_main[~(df_main["Student"].astype(str).str.strip() == "")]

    subject_columns = [
        "Maths", "English", "Kiswahili", "Chemistry", "Biology", "Physics", "CRE", "Geography",
        "History", "Agriculture", "Business Studies", "French", "Computer studies", "Home Science",
        "Woodwork"
    ]

    def all_subjects_empty(row):
        found_data = False
        for col in subject_columns:
            val = row.get(col, np.nan)
            if pd.notna(val):
                sval = str(val).strip()
                if sval != "" and sval != "Not Appeared":
                    found_data = True
                    break
        return not found_data

    df_main = df_main[~df_main.apply(all_subjects_empty, axis=1)].reset_index(drop=True)

    # ---- Calculate M% (Overall Percentage) from Subject Scores ----
    def calculate_m_percentage(row):
        valid_scores = []
        for col in subject_columns:
            if col in row.index:
                val = row[col]
                if pd.notna(val):
                    sval = str(val).strip()
                    if sval != "" and sval != "Not Appeared":
                        try:
                            numeric_val = float(sval)
                            if 0 <= numeric_val <= 100:
                                valid_scores.append(numeric_val)
                        except (ValueError, TypeError):
                            continue
        if len(valid_scores) > 0:
            return round(sum(valid_scores) / len(valid_scores), 2)
        else:
            return 0.0

    df_main["M%"] = df_main.apply(calculate_m_percentage, axis=1)

    # ---- Add Remark Column Based on Mean Grade ----
    def grade_to_remark(grade):
        if pd.isna(grade):
            return "Unknown"
        grade = str(grade).strip().upper()
        if grade in ["B", "B+", "A-", "A"]:
            return "Exceeding Expectation"
        elif grade in ["C+", "B-"]:
            return "Meeting Expectation"
        elif grade in ["C", "C-", "D+", "D", "D-", "E"]:
            return "Below Expectation"
        else:
            return "Unknown"

    if "Mean Grade" in df_main.columns:
        df_main["Remark"] = df_main["Mean Grade"].apply(grade_to_remark)

    # ---- Page Title ----
    if logo_base64:
        st.markdown(f"""
            <div class="main-header">
                <div style='background-color: #FFC300; padding: 8px; border-radius: 8px; text-align: center; box-shadow: 0 2px 4px rgba(0,0,0,0.1); position: relative; display: flex; align-items: center; justify-content: space-between;'>
                    <h1 style='color: black; margin: 0; font-size: 1.6em; font-weight: bold; flex: 1; text-align: center;'>Student Performance Analysis Dashboard</h1>
                    <img src="data:image/png;base64,{logo_base64}" style="height: 80px; width: auto; margin: 10px; padding-top: 20px" alt="SAM Elimu Logo">
                </div>
            </div>
        """, unsafe_allow_html=True)
    else:
        st.markdown("""
            <div class="main-header">
                <div style='background-color: #FFC300; padding: 8px; border-radius: 8px; text-align: center; box-shadow: 0 2px 4px rgba(0,0,0,0.1); position: relative;'>
                    <h1 style='color: black; margin: 0; font-size: 1.6em; font-weight: bold;'>Student Performance Analysis Dashboard</h1>
                </div>
            </div>
        """, unsafe_allow_html=True)

    # ==========================================
    # ---- Tertiary Performance Insights -------
    # ==========================================
    def render_tertiary_insights(data):
        """Tertiary tab: all performance-insight charts. Self-contained (settings, helpers and charts)
        so the whole feature lives in this one function. Respects the tab's filters."""
        import re

        # ---- Settings and helpers ----
        # Grade points on a 4-point scale. Letter grades map directly; the qualitative
        # KNEC (Distinction/Credit) and CBET (Mastery/Proficiency/Competent) grades map
        # to their nearest letter equivalent so every graded unit is comparable.
        TERTIARY_GRADE_POINTS = {
            "A": 4.0, "A-": 3.7, "B+": 3.5, "B": 3.0, "B-": 2.7, "C+": 2.5, "C": 2.0, "C-": 1.7,
            "D+": 1.5, "D": 1.0, "D-": 0.7, "E": 0.0, "F": 0.0,
            "DISTINCTION": 4.0, "MASTERY": 4.0,
            "CREDIT": 3.0, "PROFICIENCY": 3.0, "PROFICIENY": 3.0,
            "COMPETENT": 2.0,
        }

        # Subject areas are matched on keywords in the unit NAME (unit codes differ by university).
        # First matching group wins, so order matters (e.g. 'Engineering Mathematics' -> Mathematics).
        TERTIARY_SUBJECT_KEYWORDS = [
            ("Mathematics & Statistics", r"MATH|CALCUL|ALGEBRA|STATISTIC|PROBABILIT|GEOMETRY|DIFFERENTIAL EQUATION|NUMERICAL|QUANTITATIVE|ARITHMETIC|TRIGONOMETR|OPERATIONS RESEARCH|COMPLEX ANALYSIS|COMLPEX ANALYSIS|REAL ANALYSIS|MATEMATIC|DOFFERENTIAL|SAMPLING|TIME SERIES|DATA ANALYSIS|NUMERACY|ACTURIAL|TRIGONEM|VECTOR|ERROR ANALYSIS"),
            ("Computing & ICT", r"COMPUT|PROGRAMM|\bICT\b|DIGITAL|INFORMATION TECHNOLOGY|INFORMATION SYSTEM|INFORMATION LITERACY|DATABASE|DATA STRUCTURE|SOFTWARE|NETWORK|INTERNET|\bWEB\b|OPERATING SYSTEM|ALGORITHM|SYSTEMS? ANALYSIS|WORD PROCESSING|SPREADSHEET|SPREDSHEET|JAVA|PYTHON|INERNET|COPM|OBJECT ORIENTED|COMPUTER REPAIR"),
            ("Beauty & Cosmetology", r"COSMETOLOGY|BEAUTY|\bHAIR|BRAID|SALON|\bNAIL|MANICURE|PEDICURE|MASSAGE|FACIAL|MAKEUP|MAKE-UP|REFLEXOLOGY|ELECTROTHERAPY|FARADIC|BODY TREATMENT|CATWALK|MODELLING"),
            ("Health & Nursing", r"NURS|MIDWIFE|ANATOM|PHYSIOLOG|PHARMAC|MICROBIOLOG|PARASITOLOG|BIOCHEMISTRY|MEDIC|HEALTH|NUTRITION|DIET|\bHIV\b|\bAIDS\b|PATHOLOG|FIRST AID|EMERGENCY|CLINIC|CLICAL|DISEASE|REPRODUCTIVE|MATERNAL|IMMUNOLOG|EPIDEMIOLOG|SURGERY|SURGICAL|PAEDIATRIC|PEDIATRIC|HYGIENE|PSYCHIATR|INFECTION|URINARY|HEMATO|HAEMATO|CRITICAL CARE|CRITICALLY|LIFE SUPPORT|OUTPATIENT|SKILLS LAB|LAB TECHNIQUE|RESPIRATORY|DIGESTIVE|NEURO|PHYSIOTHER|PHYSICAL THERAPY|TRAUM|ORTHOP|SPLINT|TRACTION|EMBR[YI]OLOG|HISTOLOG|EPIME|EPIDEM|IMMUNI[SZ]|PEADIA|ONCHOLOG|ONCOLOG|RADIOLOG|BLOOD|LYMPH|BIOCHEMIS|NUTRIENT|PHSIOTHER|CLIENT CARE"),
            ("Sciences", r"PHYSICS|PYSICS|\bCHEMISTRY|\bCHEM\b|BIOLOG|BOTANY|ZOOLOGY|ECOLOGY|GENETIC|ORGANIC|INORGANIC|\bCELL\b|MOLECULAR|OPTICS|ELECTROMAGN|ELECOMAGN|KINETICS|ELECTROCHEM|THERMODYNAMIC|ELECTRICITY|MAGNETISM|METROLOGY|ENERGY|ELECROMAGN"),
            ("Engineering & Technical", r"ENGINEER|ENGINER|ELECTRICAL|ELECTRONIC|MECHANIC|DRAWING|WORKSHOP|CIRCUIT|CONSTRUCTION|STRUCTUR|SURVEY|\bCIVIL\b|MATERIALS?\b|MATEARIAL|FLUID|MACHINE|INSTRUMENTATION|MEASUREMENT|HYDRAULIC|CONCRETE|BUILDING|COSMETOLOGY|BEAUTY|\bHAIR|CARPENTRY|MASONRY|PLUMBING|WELDING|TECHNICAL|ELECTONIC|ELECTRONIS|WORKSH|ARCHITECT|AUTOCAD|\bGIS\b|PHOTOGRAMM|CARTOGRAPH|MATERAIL|ROAD|HARDWARE|TRADE THEORY|TRADE PRACTICE"),
            ("Education & Psychology", r"EDUCATION|EDUCTION|CURRICULUM|INSTRUCTION|TEACHING|PEDAGOG|PSYCHOLOG|COUNSEL|COUNCEL|GUIDANCE|LEARNING|CLASSROOM|SUBJECT METHOD|SPECIAL NEEDS|ASSESSMENT|ASSESMENT|PERSONALITY|PSYCOLOG|SUBJECTS? METHODS|GROUP TECHNIQUE|CRISIS INTERVENTION"),
            ("Communication & Languages", r"COMMUNICATION|ENGLISH|KISWAHILI|FRENCH|GERMAN|LITERATURE|LITERARY|LINGUISTIC|PHONOLOG|PHONETIC|GRAMMA|LANGUAGE|WRITING|\bORAL\b|READING|JOURNALISM|\bMEDIA\b|POETRY|DRAMA|THEATRE|\bNOVEL|MORPHOLOGY|MRPHOLOGY|SYNTAX|DISCOURSE|SPEAKING|FASIHI|LUGHA|ISIMU|MAWASILIANO|SARUFI|COMMUNICA|COMMUNCA|COMMUNICATOIN|C0MMUNICATION|STYLISTIC|COMMUNIACTION|\bOTAL\b|PROSE|PHOTOGRAPH|RADIO|TELEVISION|\bFILM\b|PUBLIC RELATIONS|MULTIMEDIA|AUDIO|SCRIPTING|INFORMATION SOURCING"),
            ("Business, Economics & Tourism", r"ACCOUNT|FINANC|BUSINESS|BUSSINESS|ECONOMIC|MANAGEMENT|ENTREPREN|MARKETING|HUMAN RESOURCE|BANKING|AUDIT|\bTAX|PROCUREMENT|COMMERCE|ADMINISTRATION|TOURISM|\bTOUR\b|HOSPITALITY|INSURANCE|ACTUARI|OFFICE|LEADERSHIP|\bHRM?\b|MANPOWER|EMPLOYEE|JOB DESIGN|STRATEG|STRAGETIC|ORGANI[SZ]ATIONAL|PURCHASING|ECONMIC|ENTRE|ENTERP|MONETARY|SALES"),
            ("Law", r"\bLAWS?\b|LEGAL|JURISPRUDENCE|CONSTITUTION|CRIMINAL|TORTS?\b|CONTRACT|EVIDENCE"),
            ("Agriculture & Environment", r"AGRIC|CROP|\bSOIL|ANIMAL|LIVESTOCK|PLANT|HORTICULT|ENVIRONMENT|FOOD|FARM|IRRIGATION|FOREST|FLORA|FAUNA|ENVIROMENT"),
            ("Social Sciences & Humanities", r"HISTOR|HOISTORY|SOCIOLOG|PHILOSOPH|RELIGI|\bCRE\b|ETHIC|GEOGRAPH|GEOLOG|GEOMORPH|CLIMATOLOG|METEOROLOG|\bMAPS?\b|SPATIAL|ARID|DEVELOPMENT|POLITIC|GOVERN|CULTUR|SOCIETY|SOCIAL|ANTHROPOLOG|GENDER|AFRICA|CRITICAL THINKING|COMMUNITY|PEACE|CONFLICT|HUMAN RIGHTS|CHRISTIAN|THEOLOG|BIBLE|REDEMPTION|IMPERIALIS|NATIONALISM|INTERNATIONAL|DEVELOPEMENT|BUREAUCRACY|DEVIANCE|SECURITY|COHESION"),
            ("Research, Practicals & Life Skills", r"RESEARCH|ATTACHMENT|PRACTICUM|PRACTICAL|FIELD COURSE|PROJECT|LIFE ?SKILL|EMPLOYABILITY|SELF AWARENESS|BEHAVIOU?RAL|CREATIVE|INNOVATION|INTERNSHIP|SEMINAR|PROFESSIONALISM|PROCESSIONALISM"),
        ]
        _SUBJECT_PATTERNS = [(name, re.compile(pattern)) for name, pattern in TERTIARY_SUBJECT_KEYWORDS]


        def _subject_area(unit_name):
            text = str(unit_name).upper()
            for name, pattern in _SUBJECT_PATTERNS:
                if pattern.search(text):
                    return name
            return "Other"


        # Colors (validated reference palette): one accent hue, status colors for outcomes.
        C_BLUE = "#2a78d6"
        C_RED = "#e34948"
        C_GOOD = "#0ca30c"
        C_CRITICAL = "#d03b3b"
        C_MISSING = "#b5b3ad"
        C_REF = "#8a8984"
        C_TEXT_MUTED = "#6b6a66"
        GRADE_BAND_COLORS = {"A": "#0d366b", "B": "#256abf", "C": "#5598e7", "D": "#9ec5f4", "E": "#cde2fb"}


        TREND_MIN_UNITS = 1       # a semester needs this many graded units to count towards a trend
        TREND_MIN_TERMS = 2       # a student needs this many such semesters to get a trend
        TREND_THRESHOLD = 0.1     # grade points per semester; smaller changes count as "Steady"
        TREND_ATTENTION = -0.2    # falling at least this fast per semester flags the student
        ATTENTION_MAX_GPA = 2.0   # an average below this (C) flags the student
        ATTENTION_MIN_FAILS = 2   # this many failed units flags the student


        def _first_int(value):
            if pd.isna(value):
                return 0
            m = re.search(r"\d+", str(value))
            return int(m.group()) if m else 0


        def _grade_band(gp):
            if gp >= 3.7:
                return "A"
            if gp >= 2.7:
                return "B"
            if gp >= 1.7:
                return "C"
            if gp >= 0.7:
                return "D"
            return "E"


        def _short(text, n=42):
            text = str(text)
            return text if len(text) <= n else text[: n - 1] + "…"


        def _style_fig(fig, height, legend=True):
            fig.update_layout(
                template="plotly_white",
                height=height,
                margin=dict(l=10, r=10, t=30 if legend else 10, b=10),
                font=dict(size=12, color="#0b0b0b"),
                hoverlabel=dict(bgcolor="white", font_size=12),
                showlegend=legend,
                legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0, title=None,
                            traceorder="normal"),
            )
            fig.update_xaxes(showgrid=False, linecolor="#d6d5d0", ticks="")
            fig.update_yaxes(gridcolor="#ecebe8", zeroline=False, linecolor="#d6d5d0")
            return fig


        def _section_title(title, how_to_read):
            st.markdown(f"##### {title}")
            st.caption(how_to_read)

        # ---- Charts ----
        st.markdown("""
            <div style='background-color: #87cefa; padding: 6px; border-radius: 4px; text-align: center; margin-bottom: 15px;'>
                <span style='color: black; font-weight: bold; font-size: 16px;'>📈 Performance Insights</span>
            </div>
        """, unsafe_allow_html=True)

        df = data.copy()
        df["GP"] = df["Grade"].astype(str).str.strip().str.upper().map(TERTIARY_GRADE_POINTS)
        # A unit recorded only as FAIL (no letter grade) counts as E = 0 so failures never drop out of averages.
        # A unit recorded only as PASS stays out: it could be anything from A to D.
        df.loc[df["GP"].isna() & (df["Result"] == "FAIL"), "GP"] = 0.0
        bare_pass_units = int((df["GP"].isna() & (df["Result"] == "PASS")).sum())
        df["Year_No"] = df["Year"].apply(_first_int)
        df["Sem_No"] = df["Semester"].apply(_first_int)
        df["Term_Key"] = df["Year_No"] * 10 + df["Sem_No"]
        df["Term"] = np.where(
            df["Sem_No"] > 0,
            "Y" + df["Year_No"].astype(str) + " S" + df["Sem_No"].astype(str),
            "Y" + df["Year_No"].astype(str),
        )
        df["Has_Result"] = df["Result"].isin(["PASS", "FAIL"])

        graded = df.dropna(subset=["GP"]).copy()
        if graded.empty:
            st.info("No graded units (letter or competency grades) for the current filters, so grade-point insights are unavailable.")
            return

        # ---- Student-level aggregates ----
        per_student = df.groupby("Student").agg(
            School=("School", "first"),
            Course=("Course", "first"),
            Units=("Unit Name", "count"),
            With_Result=("Has_Result", "sum"),
            Fails=("Result", lambda s: (s == "FAIL").sum()),
        )
        per_student["Completeness"] = np.where(
            per_student["Units"] > 0, per_student["With_Result"] / per_student["Units"] * 100, 0
        )
        per_student = per_student.join(graded.groupby("Student")["GP"].agg(GPA="mean", Graded_Units="count"))

        # ---- Trend across all semesters ----
        # A semester counts if it has at least TREND_MIN_UNITS graded units; a student needs at least
        # TREND_MIN_TERMS such semesters. A straight line is fitted through their semester averages
        # (semesters with more units weigh more); its slope is the average change per semester.
        term_units = (
            graded.groupby(["Student", "Term_Key", "Term"])
            .agg(GP=("GP", "mean"), Units=("GP", "count"))
            .reset_index()
        )
        term_index = {k: i for i, k in enumerate(sorted(term_units["Term_Key"].unique()))}
        term_units["X"] = term_units["Term_Key"].map(term_index)
        usable_terms = term_units[term_units["Units"] >= TREND_MIN_UNITS].sort_values(["Student", "Term_Key"])
        trend_rows = []
        for student, grp in usable_terms.groupby("Student"):
            steps = [f"{t}: {g:.1f}" for t, g in zip(grp["Term"], grp["GP"])]
            path = "<br>".join(" → ".join(steps[i:i + 4]) for i in range(0, len(steps), 4))
            slope = (np.polyfit(grp["X"], grp["GP"], 1, w=np.sqrt(grp["Units"]))[0]
                     if len(grp) >= TREND_MIN_TERMS else np.nan)
            trend_rows.append({"Student": student, "Slope": slope, "Terms": len(grp), "Path": path})
        trend = pd.DataFrame(trend_rows, columns=["Student", "Slope", "Terms", "Path"]).set_index("Student")
        trend["Trend"] = np.select(
            [trend["Slope"] > TREND_THRESHOLD, trend["Slope"] < -TREND_THRESHOLD, trend["Slope"].notna()],
            ["Improving", "Declining", "Steady"], default="Too early to tell",
        )

        # ---- Insight KPIs ----
        overall_gpa = graded["GP"].mean()
        completeness = df["Has_Result"].mean() * 100 if len(df) else 0
        improving = int((trend["Trend"] == "Improving").sum())
        declining = int((trend["Trend"] == "Declining").sum())
        below_c = int((per_student["GPA"] < 2.0).sum())

        k1, k2, k3, k4, k5 = st.columns(5)
        kpis = [
            (k1, "Average Grade Point", f"{overall_gpa:.2f} / 4", "#87cefa"),
            (k2, "Results Reported", f"{completeness:.0f}%", "#87cefa"),
            (k3, "Students Below C Average", f"{below_c}", "#f8d7da"),
            (k4, "Students Improving", f"{improving}", "#d4edda"),
            (k5, "Students Declining", f"{declining}", "#f8d7da"),
        ]
        for col, label, value, bg in kpis:
            with col:
                st.markdown(f'<div class="metric-header" style="background-color: {bg};">{label}</div>', unsafe_allow_html=True)
                st.markdown(f'<div class="metric-card"><div class="metric-value">{value}</div></div>', unsafe_allow_html=True)
        st.caption(
            "Grades are scored A=4, B=3, C=2, D=1, E=0 (Distinction/Mastery=4, Credit/Proficiency=3, "
            "Competent=2); a Fail with no grade counts as E. Units marked only Pass "
            f"({bare_pass_units} here) or not yet reported have no score, so they are left out of the averages. "
            "Improving/declining is based on each student's grades across all their semesters."
        )

        # ---- Row 2: institution reporting + course grade mix ----
        r2c1, r2c2 = st.columns(2)

        with r2c1:
            _section_title(
                "Result outcomes by institution",
                "How are students doing at each institution, and where are results still missing? Each bar shows "
                "the share of units **passed**, **failed** and **not yet reported**. Institutions with the highest "
                "pass rate are at the top; long grey bars show where to follow up for results.",
            )
            inst = df.dropna(subset=["School"]).copy()
            if inst.empty:
                st.info("No institution information for the current filters.")
            else:
                inst["Outcome"] = inst["Result"].map({"PASS": "Passed", "FAIL": "Failed"}).fillna("No result yet")
                counts = inst.pivot_table(index="School", columns="Outcome", values="Student",
                                          aggfunc="count", fill_value=0)
                for col in ["Passed", "Failed", "No result yet"]:
                    if col not in counts:
                        counts[col] = 0
                totals = counts.sum(axis=1)
                pct = counts.div(totals, axis=0) * 100
                pct = pct.sort_values(["Passed", "Failed"], ascending=[True, False])
                fig = go.Figure()
                for outcome, color in [("Passed", C_GOOD), ("Failed", C_CRITICAL), ("No result yet", C_MISSING)]:
                    fig.add_trace(go.Bar(
                        y=[_short(s, 38) for s in pct.index], x=pct[outcome], name=outcome, orientation="h",
                        marker=dict(color=color, line=dict(color="white", width=1)),
                        customdata=np.stack([counts.loc[pct.index, outcome], totals.loc[pct.index], pct.index], axis=-1),
                        hovertemplate="<b>%{customdata[2]}</b><br>" + outcome
                                      + ": %{customdata[0]} of %{customdata[1]} units (%{x:.0f}%)<extra></extra>",
                    ))
                fig.update_layout(barmode="stack", bargap=0.25)
                fig.update_xaxes(range=[0, 100], title="Share of units (%)", ticksuffix="%")
                fig.update_yaxes(title=None, gridcolor="rgba(0,0,0,0)")
                st.plotly_chart(_style_fig(fig, max(360, 24 * len(pct) + 110)), use_container_width=True)

        with r2c2:
            _section_title(
                "Grade mix by course",
                "Which courses produce the best grades? Each bar shows how a course's grades split between "
                "A, B, C, D and E (darker = better). The strongest courses are at the top. "
                "Courses with fewer than 5 graded units are left out.",
            )
            course_data = graded.dropna(subset=["Course"]).copy()
            course_data["Band"] = course_data["GP"].apply(_grade_band)
            course_n = course_data.groupby("Course")["GP"].agg(["mean", "count"])
            course_n = course_n[course_n["count"] >= 5].sort_values("mean")
            if course_n.empty:
                st.info("Not enough graded units per course for the current filters.")
            else:
                course_data = course_data[course_data["Course"].isin(course_n.index)]
                mix = (course_data.pivot_table(index="Course", columns="Band", values="GP", aggfunc="count", fill_value=0)
                       .reindex(index=course_n.index, columns=list(GRADE_BAND_COLORS), fill_value=0))
                mix_pct = mix.div(mix.sum(axis=1), axis=0) * 100
                labels = [_short(c, 38) for c in mix_pct.index]
                fig = go.Figure()
                for band, color in GRADE_BAND_COLORS.items():
                    fig.add_trace(go.Bar(
                        y=labels, x=mix_pct[band], name=band, orientation="h",
                        marker=dict(color=color, line=dict(color="white", width=1)),
                        customdata=np.stack([mix[band], course_n["count"], course_n["mean"], mix_pct.index], axis=-1),
                        hovertemplate="<b>%{customdata[3]}</b><br>Grade " + band
                                      + ": %{customdata[0]} of %{customdata[1]} units (%{x:.0f}%)"
                                      "<br>Course average: %{customdata[2]:.2f}<extra></extra>",
                    ))
                fig.update_layout(barmode="stack", bargap=0.25)
                fig.update_xaxes(range=[0, 100], title="Share of graded units (%)", ticksuffix="%")
                fig.update_yaxes(title=None, gridcolor="rgba(0,0,0,0)")
                _style_fig(fig, max(360, 24 * len(mix_pct) + 110))
                fig.update_layout(legend_title_text="Grade:")
                st.plotly_chart(fig, use_container_width=True)

        st.markdown("<br>", unsafe_allow_html=True)

        # ---- Row 4: improvement trend + toughest subject areas ----
        r4c1, r4c2 = st.columns(2)

        with r4c1:
            _section_title(
                "Who is improving, who is slipping",
                "Is each student's performance going up or down over time? Each bar shows how much their average "
                f"grade changes per semester, using all their graded semesters (students with at least {TREND_MIN_TERMS}). "
                "**Blue** = improving, **red** = declining, **grey** = roughly steady. "
                "Hover over a bar to see the student's average for each semester.  \n"
                f"A change of less than {TREND_THRESHOLD} grade points per semester (A=4 … E=0) counts as steady.",
            )
            rated = trend[trend["Slope"].notna()].sort_values("Slope").reset_index()
            if rated.empty:
                st.info(f"No students with {TREND_MIN_TERMS} or more graded semesters for the current filters.")
            else:
                colors = rated["Trend"].map({"Improving": C_BLUE, "Declining": C_RED, "Steady": C_MISSING})
                fig = go.Figure(go.Bar(
                    y=rated["Student"], x=rated["Slope"], orientation="h",
                    marker=dict(color=colors, line=dict(color="white", width=1)),
                    customdata=rated[["Trend", "Terms", "Path"]],
                    hovertemplate="<b>%{y}</b> · %{customdata[0]}<br>Trend: %{x:+.2f} grade points per semester"
                                  "<br>Across %{customdata[1]} semesters:<br>%{customdata[2]}<extra></extra>",
                ))
                fig.add_vline(x=0, line=dict(color=C_REF, width=1))
                fig.update_xaxes(title="Average change in grade point per semester", zeroline=False,
                                 showgrid=True, gridcolor="#ecebe8")
                fig.update_yaxes(title=None, gridcolor="rgba(0,0,0,0)", type="category")
                fig.update_layout(bargap=0.3)
                st.plotly_chart(_style_fig(fig, max(360, 20 * len(rated) + 80), legend=False), use_container_width=True)

        with r4c2:
            _section_title(
                "Toughest subject areas",
                "Which subjects do students find hardest? Each bar shows the average grade in a subject area, "
                "hardest at the top. **Red** subjects are below the overall average. Units are grouped by their "
                "name (e.g. Calculus and Statistics → Mathematics), so the same subject is compared across "
                "universities. Hover to see example units.",
            )
            subj = graded[graded["Unit Name"].notna()].copy()
            subj["Area"] = subj["Unit Name"].apply(_subject_area)
            subj = subj[subj["Area"] != "Other"]
            areas = subj.groupby("Area").agg(
                Mean=("GP", "mean"), Units=("GP", "count"), Students=("Student", "nunique"),
                Schools=("School", "nunique"),
                # Most common units in the area, one per line (short, so the tooltip isn't cut off at the edge).
                Example=("Unit Name", lambda s: "<br>".join(
                    "• " + _short(u, 34) for u in pd.Series(s).dropna().astype(str).str.strip().str.title()
                    .value_counts().index[:4])),
            )
            areas = areas[areas["Units"] >= 8].sort_values("Mean", ascending=False)
            if areas.empty:
                st.info("Not enough graded units per subject area for the current filters.")
            else:
                fig = go.Figure()
                fig.add_trace(go.Bar(
                    y=areas.index, x=areas["Mean"], orientation="h", name="Average grade point",
                    marker=dict(color=np.where(areas["Mean"] < overall_gpa, C_RED, C_BLUE),
                                line=dict(color="white", width=1)),
                    customdata=areas[["Units", "Students", "Schools", "Example"]],
                    hovertemplate="<b>%{y}</b><br>Average grade point: %{x:.2f}<br>%{customdata[0]} graded units"
                                  "<br>%{customdata[1]} students · %{customdata[2]} institutions"
                                  "<br>Most common units:<br>%{customdata[3]}<extra></extra>",
                ))
                fig.update_layout(hoverlabel=dict(align="left"))
                fig.add_vline(x=overall_gpa, line=dict(color=C_REF, width=1, dash="dot"),
                              annotation_text=f"Overall {overall_gpa:.2f}", annotation_position="top",
                              annotation_font=dict(color=C_TEXT_MUTED, size=11))
                fig.update_xaxes(range=[0, 4.2], title="Average grade point", dtick=1, showgrid=True, gridcolor="#ecebe8")
                fig.update_yaxes(title=None, gridcolor="rgba(0,0,0,0)", type="category")
                fig.update_layout(bargap=0.3)
                _style_fig(fig, max(360, 24 * len(areas) + 100), legend=False)
                fig.update_layout(margin=dict(t=30))
                st.plotly_chart(fig, use_container_width=True)

        # ---- Students needing attention ----
        # Only genuinely alarming academic signals; missing results are a reporting issue, not a student risk.
        attention = per_student.join(trend[["Slope"]].rename(columns={"Slope": "Change"})).reset_index()
        reasons = []
        for _, r in attention.iterrows():
            why = []
            if pd.notna(r["GPA"]) and r["GPA"] < ATTENTION_MAX_GPA:
                why.append(f"below C average ({r['GPA']:.2f})")
            if r["Fails"] >= ATTENTION_MIN_FAILS:
                why.append(f"{int(r['Fails'])} failed units")
            if pd.notna(r["Change"]) and r["Change"] <= TREND_ATTENTION:
                why.append(f"grades falling fast ({r['Change']:+.2f} per semester)")
            reasons.append("; ".join(why))
        attention["Why flagged"] = reasons
        attention = attention[attention["Why flagged"] != ""]
        st.markdown("##### 🚩 Students needing attention")
        st.caption(
            f"Students with a below-C average, {ATTENTION_MIN_FAILS}+ failed units, or grades falling by "
            f"{abs(TREND_ATTENTION)}+ grade points per semester."
        )
        if attention.empty:
            st.success("No students flagged under the current filters.")
        else:
            attention["Flags"] = attention["Why flagged"].str.count(";") + 1
            attention = attention.sort_values(["Flags", "GPA"], ascending=[False, True])
            st.dataframe(
                attention[["Student", "School", "Course", "GPA", "Change", "Fails", "Why flagged"]],
                use_container_width=True, hide_index=True, height=min(400, 36 * len(attention) + 40),
                column_config={
                    "GPA": st.column_config.NumberColumn("Avg grade point", format="%.2f"),
                    "Change": st.column_config.NumberColumn("Trend / semester", format="%+.2f"),
                    "Fails": st.column_config.NumberColumn("Failed units"),
                    "Why flagged": st.column_config.TextColumn("Why flagged", width="large"),
                },
            )


    def determine_graduation_status(value):
        invalid_result = {
            "status": "Please correct the graduation date format",
            "icon": "⚠️",
            "color": "#b45309",
            "bg_color": "#fff7ed",
            "formatted": "Not provided",
        }

        if pd.isna(value) or str(value).strip() == "":
            return invalid_result

        raw_value = str(value).strip()
        cleaned = re.sub(r"\s+", " ", raw_value).strip()
        cleaned = re.sub(r"(\d+)(st|nd|rd|th)", r"\1", cleaned, flags=re.IGNORECASE)

        if re.search(r"(?:or|/)", cleaned, flags=re.IGNORECASE):
            return invalid_result

        month_names = [
            "january", "february", "march", "april", "may", "june",
            "july", "august", "september", "october", "november", "december"
        ]
        if not re.search(r"\d{4}", cleaned, flags=re.IGNORECASE):
            return invalid_result

        if not any(month in cleaned.lower() for month in month_names):
            return invalid_result

        formats = [
            "%B %Y", "%b %Y", "%d %B %Y", "%d %b %Y",
            "%B, %Y", "%b, %Y", "%d %B, %Y", "%d %b, %Y"
        ]

        parsed_date = None
        for fmt in formats:
            try:
                parsed_date = datetime.strptime(cleaned, fmt)
                break
            except ValueError:
                continue

        if parsed_date is None:
            return invalid_result

        formatted = parsed_date.strftime("%B %Y")
        if parsed_date.date() <= datetime.now().date():
            return {
                "status": "Graduated",
                "icon": "✅",
                "color": "#166534",
                "bg_color": "#dcfce7",
                "formatted": formatted,
            }

        return {
            "status": "Not graduated yet",
            "icon": "🎓",
            "color": "#1d4ed8",
            "bg_color": "#dbeafe",
            "formatted": formatted,
        }

    # ---- Tab Structure ----
    tab1, tab2, tab4, tab5, tab6, tab7 = st.tabs(["📊 Overall High School Analysis", "👨‍🎓 Individual High School Analysis", "🚪 Dropouts", "🎓 Overall Tertiary Analysis", "📇 Individual Tertiary Analysis", "🎓 Alumni"])

    # --- Tab 1 ---
    with tab1:
        main_col, filter_col = st.columns([4, 1])

        with filter_col:
            st.markdown("""
                <div style='background-color: #87cefa; padding: 1px 0; border-radius: 1px; text-align: center; margin-bottom: 0.1px;'>
                    <span style='color: black; font-weight: bold; font-size: 16px;'>🔍 Filter Students</span>
                </div>
            """, unsafe_allow_html=True)

            team = st.selectbox("Team Name", options=["All"] + sorted([str(x) for x in df_main["Team Name"].dropna().unique().tolist()]))

            filtered_for_options = df_main.copy()
            if team and team != "All":
                filtered_for_options = filtered_for_options[filtered_for_options["Team Name"].astype(str) == team]

            if "Form" in filtered_for_options.columns:
                available_forms = sorted([str(x) for x in filtered_for_options["Form"].dropna().unique().tolist()])
                form = st.multiselect("Form", options=available_forms)
                if form:
                    filtered_for_options = filtered_for_options[filtered_for_options["Form"].astype(str).isin(form)]
            else:
                form = []

            available_periods = sorted([str(x) for x in filtered_for_options["Period"].dropna().unique().tolist()])
            period = st.multiselect("Period (type to search)", options=available_periods, max_selections=5, help="Start typing to quickly find a period.")

            if period:
                filtered_for_options = filtered_for_options[filtered_for_options["Period"].astype(str).isin(period)]

            if "School" in filtered_for_options.columns:
                available_schools = sorted([str(x) for x in filtered_for_options["School"].dropna().unique().tolist()])
                school = st.multiselect("School", options=available_schools)
                if school:
                    filtered_for_options = filtered_for_options[filtered_for_options["School"].astype(str).isin(school)]
            else:
                school = []

            if "Mean Grade" in filtered_for_options.columns:
                available_grades = sorted([str(x) for x in filtered_for_options["Mean Grade"].dropna().unique().tolist()])
                grade = st.multiselect("Mean Grade", options=available_grades)
                if grade:
                    filtered_for_options = filtered_for_options[filtered_for_options["Mean Grade"].astype(str).isin(grade)]
            else:
                grade = []

            if "Donor" in filtered_for_options.columns:
                available_donors = sorted([str(x) for x in filtered_for_options["Donor"].dropna().unique().tolist()])
                donor = st.multiselect("Donor", options=available_donors)
                if donor:
                    filtered_for_options = filtered_for_options[filtered_for_options["Donor"].astype(str).isin(donor)]
            else:
                donor = []

            if "Home County" in filtered_for_options.columns:
                available_counties = sorted([str(x) for x in filtered_for_options["Home County"].dropna().unique().tolist()])
                county = st.multiselect("Home County", options=available_counties)
            else:
                county = []

            marks_range = st.slider("% Marks", 0, 100, (0, 100))

        filtered = df_main.copy()

        if team and team != "All":
            filtered = filtered[filtered["Team Name"].astype(str) == team]
        if form:
            filtered = filtered[filtered["Form"].astype(str).isin(form)]
        if period:
            filtered = filtered[filtered["Period"].astype(str).isin(period)]
        if school:
            filtered = filtered[filtered["School"].astype(str).isin(school)]
        if grade:
            filtered = filtered[filtered["Mean Grade"].astype(str).isin(grade)]
        if donor:
            filtered = filtered[filtered["Donor"].astype(str).isin(donor)]
        if county:
            filtered = filtered[filtered["Home County"].astype(str).isin(county)]
        if "M%" in filtered.columns:
            filtered = filtered[(filtered["M%"] >= marks_range[0]) & (filtered["M%"] <= marks_range[1])]

        filtered = filtered.copy()

        for col in subject_columns:
            if col in filtered.columns:
                filtered[col] = filtered[col].replace("Not Appeared", np.nan)
                filtered[col] = pd.to_numeric(filtered[col], errors='coerce')

        with main_col:
            st.markdown("---")
            main_cols_row1 = st.columns(3)

            with main_cols_row1[0]:
                st.markdown('<div class="metric-header">Number of Students</div>', unsafe_allow_html=True)
                unique_students = filtered["Student"].nunique() if "Student" in filtered.columns else 0
                hs_students = high_school_unique_students if high_school_unique_students is not None else "N/A"
                st.markdown(f"""
                    <div class="metric-card">
                        <div class="metric-value">{hs_students}</div>
                    </div>
                """, unsafe_allow_html=True)

            with main_cols_row1[1]:
                st.markdown('<div class="metric-header">Average Score in Sciences</div>', unsafe_allow_html=True)
                science_subjects = ["Maths", "Biology", "Chemistry", "Physics"]
                science_metrics = []
                for subject in science_subjects:
                    if subject in filtered.columns:
                        science_metrics.append((subject, filtered[subject].mean()))

                if science_metrics:
                    sci_cols = st.columns(len(science_metrics))
                    for i, (label, value) in enumerate(science_metrics):
                        display_value = f"{value:.0f}" if pd.notnull(value) else "--"
                        with sci_cols[i]:
                            st.markdown(f"""
                                <div class="metric-card">
                                    <div class="metric-label">{label}</div>
                                    <div class="metric-value">{display_value}</div>
                                </div>
                            """, unsafe_allow_html=True)

            with main_cols_row1[2]:
                st.markdown('<div class="metric-header">Average Score in Languages</div>', unsafe_allow_html=True)
                language_subjects = ["English", "Kiswahili", "French"]
                language_metrics = []
                for subject in language_subjects:
                    if subject in filtered.columns:
                        language_metrics.append((subject, filtered[subject].mean()))

                if language_metrics:
                    lang_cols = st.columns(len(language_metrics))
                    for i, (label, value) in enumerate(language_metrics):
                        display_value = f"{value:.0f}" if pd.notnull(value) else "--"
                        with lang_cols[i]:
                            st.markdown(f"""
                                <div class="metric-card">
                                    <div class="metric-label">{label}</div>
                                    <div class="metric-value">{display_value}</div>
                                </div>
                            """, unsafe_allow_html=True)

            main_cols_row2 = st.columns([1, 2])

            with main_cols_row2[0]:
                st.markdown('<div class="metric-header">Average Score in Humanities</div>', unsafe_allow_html=True)
                humanities_subjects = ["History", "Geography", "CRE"]
                humanities_metrics = []
                for subject in humanities_subjects:
                    if subject in filtered.columns:
                        humanities_metrics.append((subject, filtered[subject].mean()))

                if humanities_metrics:
                    hum_cols = st.columns(len(humanities_metrics))
                    for i, (label, value) in enumerate(humanities_metrics):
                        display_value = f"{value:.0f}" if pd.notnull(value) else "--"
                        with hum_cols[i]:
                            st.markdown(f"""
                                <div class="metric-card">
                                    <div class="metric-label">{label}</div>
                                    <div class="metric-value">{display_value}</div>
                                </div>
                            """, unsafe_allow_html=True)

            with main_cols_row2[1]:
                st.markdown('<div class="metric-header">Average Score in Technical Subjects</div>', unsafe_allow_html=True)
                technical_subjects = ["Computer studies", "Business Studies", "Woodwork", "Home Science", "Agriculture"]
                technical_metrics = []
                for subject in technical_subjects:
                    if subject in filtered.columns:
                        technical_metrics.append((subject, filtered[subject].mean()))

                if technical_metrics:
                    tech_cols = st.columns(len(technical_metrics))
                    for i, (label, value) in enumerate(technical_metrics):
                        display_value = f"{value:.0f}" if pd.notnull(value) else "--"
                        with tech_cols[i]:
                            st.markdown(f"""
                                <div class="metric-card">
                                    <div class="metric-label">{label}</div>
                                    <div class="metric-value">{display_value}</div>
                                </div>
                            """, unsafe_allow_html=True)

        # --- FULL WIDTH CHARTS ---
        st.markdown("---")
        chart1, chart2 = st.columns(2)

        if "Remark" in filtered.columns:
            remark_counts = filtered["Remark"].value_counts()
            fig1 = px.pie(
                values=remark_counts.values,
                names=remark_counts.index,
                title="Performance Level Distribution",
                color_discrete_sequence=px.colors.qualitative.Set3
            )
            fig1.update_traces(hovertemplate='<b>%{label}</b><br>Count: %{value}<br>Percentage: %{percent}<extra></extra>')
            chart1.plotly_chart(fig1, use_container_width=True)

        if "Mean Grade" in filtered.columns:
            grade_counts = filtered["Mean Grade"].value_counts()
            if len(grade_counts) > 0:
                grade_order = ["A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "D-", "E"]
                ordered_grades = [grade for grade in grade_order if grade in grade_counts.index]
                ordered_counts = [grade_counts[grade] for grade in ordered_grades]

                fig2 = px.bar(
                    x=ordered_grades,
                    y=ordered_counts,
                    labels={"x": "Grade", "y": "Number of Students"},
                    title="Student Distribution by Grade",
                    color=ordered_counts,
                    color_continuous_scale="viridis"
                )
                fig2.update_traces(hovertemplate='<b>Grade %{x}</b><br>Students: %{y}<extra></extra>')
                fig2.update_layout(
                    xaxis={'categoryorder': 'array', 'categoryarray': ordered_grades},
                    showlegend=False
                )
                chart2.plotly_chart(fig2, use_container_width=True)
            else:
                chart2.info("No grade data available for this selection.")

        chart3, chart4 = st.columns(2)
        existing_subjects = [sub for sub in subject_columns if sub in filtered.columns]
        if existing_subjects:
            subject_avg = filtered[existing_subjects].mean().sort_values()
            concern_subjects = subject_avg[subject_avg < 55]
            if not concern_subjects.empty:
                fig3 = px.bar(
                    x=concern_subjects.index,
                    y=concern_subjects.values,
                    labels={"x": "Subject", "y": "Average Score (%)"},
                    title="Subjects Needing Attention (Avg < 55%)",
                    color=concern_subjects.values,
                    color_continuous_scale="Reds"
                )
                fig3.update_traces(hovertemplate='<b>%{x}</b><br>Average: %{y:.1f}%<extra></extra>')
                fig3.update_layout(showlegend=False, xaxis_tickangle=-45)
                chart3.plotly_chart(fig3, use_container_width=True)
            else:
                chart3.info("No subjects of concern (all averages >= 55%).")

        if "M%" in filtered.columns and "Student" in filtered.columns:
            top_students = filtered.sort_values("M%", ascending=False).drop_duplicates("Student").head(5)
            fig4 = px.bar(
                top_students,
                x="Student",
                y="M%",
                title="Overall Performance Distribution",
                color="M%",
                color_continuous_scale="Greens"
            )
            fig4.update_layout(
                xaxis_title="Student",
                yaxis_title="M%",
                showlegend=False
            )
            chart4.plotly_chart(fig4, use_container_width=True)

    # --- Tab 2 ---
    with tab2:
        st.markdown("### 👨‍🎓 High School Individual Student Analysis")
        if "Student" in df_main.columns:
            student_list = []
            for student in df_main["Student"].dropna().unique():
                student_str = str(student).strip()
                if (student_str and
                    student_str not in ["Category Distribution", "CATEGORY DISTRIBUTION", "category distribution"] and
                    not student_str.lower().startswith("category") and
                    not student_str.lower().startswith("total") and
                    not student_str.lower().startswith("average") and
                    len(student_str) > 2):
                    student_list.append(student_str)
            student_list = sorted(student_list)
            selected_student = st.selectbox("Select a Student", options=student_list)
            if selected_student:
                student_data = df_main[df_main["Student"] == selected_student]
                if not student_data.empty:
                    col1, col2 = st.columns(2)
                    with col1:
                        st.markdown("#### 📊 Student Information")
                        if "School" in student_data.columns:
                            st.write(f"**School:** {student_data['School'].iloc[0] if not pd.isna(student_data['School'].iloc[0]) else 'N/A'}")
                        if "Form" in student_data.columns:
                            st.write(f"**Form:** {student_data['Form'].iloc[0] if not pd.isna(student_data['Form'].iloc[0]) else 'N/A'}")
                        if "Team Name" in student_data.columns:
                            st.write(f"**Team:** {student_data['Team Name'].iloc[0] if not pd.isna(student_data['Team Name'].iloc[0]) else 'N/A'}")
                        if "Home County" in student_data.columns:
                            st.write(f"**Home County:** {student_data['Home County'].iloc[0] if not pd.isna(student_data['Home County'].iloc[0]) else 'N/A'}")
                    with col2:
                        st.markdown("#### 🎯 Performance Metrics")
                        if "Mean Grade" in student_data.columns:
                            st.write(f"**Mean Grade:** {student_data['Mean Grade'].iloc[0] if not pd.isna(student_data['Mean Grade'].iloc[0]) else 'N/A'}")
                        if "M%" in student_data.columns:
                            st.write(f"**Overall Percentage:** {student_data['M%'].iloc[0] if not pd.isna(student_data['M%'].iloc[0]) else 'N/A'}%")
                        if "Remark" in student_data.columns:
                            st.write(f"**Remark:** {student_data['Remark'].iloc[0] if not pd.isna(student_data['Remark'].iloc[0]) else 'N/A'}")

                    available_periods = sorted([str(x) for x in student_data["Period"].dropna().unique()]) if "Period" in student_data.columns else []
                    selected_period = None
                    if available_periods:
                        selected_period = st.selectbox("Select Period for Subject Performance", options=available_periods)
                    st.markdown("#### 📚 Subject Performance")
                    if selected_period:
                        period_data = student_data[student_data["Period"].astype(str) == selected_period]
                    else:
                        period_data = student_data
                    subject_scores = []
                    subject_names = []
                    for subject in subject_columns:
                        if subject in period_data.columns:
                            score = period_data[subject].iloc[0]
                            if pd.notna(score) and str(score).strip() not in ["Not Appeared", ""]:
                                try:
                                    numeric_score = float(score)
                                    subject_scores.append(numeric_score)
                                    subject_names.append(subject)
                                except:
                                    pass
                    if subject_scores and subject_names:
                        fig_subjects = px.bar(
                            x=subject_names,
                            y=subject_scores,
                            title=f"Subject Scores for {selected_student} ({selected_period if selected_period else 'All Periods'})",
                            labels={"x": "Subject", "y": "Score"},
                            color=subject_scores,
                            color_continuous_scale="viridis"
                        )
                        fig_subjects.update_traces(hovertemplate='<b>%{x}</b><br>Subject Score: %{y}<extra></extra>')
                        fig_subjects.add_hline(y=60, line_dash="dash", line_color="red", annotation_text="Pass Mark (60%)")
                        st.plotly_chart(fig_subjects, use_container_width=True)
                        avg_score = np.mean(subject_scores)
                        subjects_below_60 = [name for name, score in zip(subject_names, subject_scores) if score < 60]
                        subjects_above_80 = [name for name, score in zip(subject_names, subject_scores) if score >= 80]
                        col1, col2, col3 = st.columns(3)
                        with col1:
                            st.metric("Average Score", f"{avg_score:.1f}%")
                        with col2:
                            st.metric("Subjects Below 60%", len(subjects_below_60))
                        with col3:
                            st.metric("Subjects Above 80%", len(subjects_above_80))
                        if subjects_below_60:
                            st.warning(f"**Subjects needing improvement:** {', '.join(subjects_below_60)}")
                        if subjects_above_80:
                            st.success(f"**Strong subjects:** {', '.join(subjects_above_80)}")

                    not_appeared_subjects = []
                    for subject in subject_columns:
                        if subject in period_data.columns:
                            score = period_data[subject].iloc[0]
                            if pd.notna(score) and str(score).strip() == "Not Appeared":
                                not_appeared_subjects.append(subject)
                    if not_appeared_subjects:
                        st.info(f"**Subjects not appeared:** {', '.join(not_appeared_subjects)}")

                    st.markdown("#### 📈 Progress Over Time")
                    student_all_periods = df_main[df_main["Student"] == selected_student]

                    if "Period" in student_all_periods.columns:
                        unique_periods = student_all_periods["Period"].dropna().unique()
                        def period_to_float(period_str):
                            try:
                                return float(str(period_str).strip())
                            except:
                                return 0.0
                        sorted_periods = sorted(unique_periods, key=period_to_float)

                        if len(unique_periods) > 1:
                            progress_data = []
                            for period in sorted_periods:
                                period_data = student_all_periods[student_all_periods["Period"] == period]
                                if not period_data.empty:
                                    latest_record = period_data.iloc[-1]
                                    row_data = {"Period": str(period)}
                                    if "M%" in period_data.columns and pd.notna(latest_record["M%"]):
                                        try:
                                            m_percent = float(latest_record["M%"])
                                            if m_percent > 0 and m_percent <= 100:
                                                row_data["Overall %"] = m_percent
                                        except:
                                            pass
                                    for subject in subject_columns:
                                        if subject in period_data.columns and pd.notna(latest_record[subject]):
                                            try:
                                                score_val = str(latest_record[subject]).strip()
                                                if score_val != "Not Appeared" and score_val != "":
                                                    score = float(score_val)
                                                    if score > 0 and score <= 100:
                                                        row_data[subject] = score
                                            except:
                                                pass
                                    if len(row_data) > 1:
                                        progress_data.append(row_data)

                            if len(progress_data) > 1:
                                progress_df = pd.DataFrame(progress_data)
                                if "Overall %" in progress_df.columns and progress_df["Overall %"].notna().sum() > 1:
                                    overall_df = progress_df.dropna(subset=["Overall %"])
                                    if len(overall_df) > 1:
                                        fig_overall = px.line(
                                            overall_df,
                                            x="Period",
                                            y="Overall %",
                                            title=f"Overall Performance Trend for {selected_student}",
                                            markers=True,
                                            line_shape="linear"
                                        )
                                        fig_overall.update_layout(
                                            xaxis_title="Period",
                                            yaxis_title="Overall Percentage (%)",
                                            xaxis=dict(type='category'),
                                            showlegend=True
                                        )
                                        st.plotly_chart(fig_overall, use_container_width=True)

                                        first_score = overall_df["Overall %"].iloc[0]
                                        last_score = overall_df["Overall %"].iloc[-1]
                                        change = last_score - first_score

                                        col1, col2, col3 = st.columns(3)
                                        with col1:
                                            st.metric("First Period", f"{first_score:.1f}%")
                                        with col2:
                                            st.metric("Latest Period", f"{last_score:.1f}%")
                                        with col3:
                                            st.metric("Change", f"{change:+.1f}%", delta=f"{change:+.1f}%")
                                    else:
                                        st.info("Overall percentage data available but insufficient valid data points for trend.")
                                else:
                                    st.info("Overall percentage data not available or insufficient for trend analysis.")

                                subject_cols = [col for col in progress_df.columns if col not in ["Period", "Overall %"]]
                                if subject_cols:
                                    melted_data = []
                                    for _, row in progress_df.iterrows():
                                        for subject in subject_cols:
                                            if pd.notna(row[subject]):
                                                melted_data.append({
                                                    "Period": row["Period"],
                                                    "Subject": subject,
                                                    "Score": row[subject]
                                                })
                                    if melted_data:
                                        melted_df = pd.DataFrame(melted_data)
                                        subject_counts = melted_df.groupby("Subject").size()
                                        valid_subjects = subject_counts[subject_counts >= 2].index.tolist()
                                        if valid_subjects:
                                            filtered_melted = melted_df[melted_df["Subject"].isin(valid_subjects)]
                                            fig_subjects = px.line(
                                                filtered_melted,
                                                x="Period",
                                                y="Score",
                                                color="Subject",
                                                title=f"Subject-wise Performance Trend for {selected_student}",
                                                markers=True
                                            )
                                            fig_subjects.update_layout(
                                                xaxis_title="Period",
                                                yaxis_title="Score (%)",
                                                xaxis=dict(type='category'),
                                                showlegend=True
                                            )
                                            st.plotly_chart(fig_subjects, use_container_width=True)
                                        else:
                                            st.info("Insufficient subject data points for trend analysis.")
                                    else:
                                        st.info("No valid subject scores found for trend analysis.")
                            else:
                                st.info("Not enough valid data points to show progress trend.")
                        else:
                            st.info("Only one period of data available for this student.")
                    else:
                        st.info("Period information not available in the data.")

                    st.markdown("#### Detailed Records")
                    detailed_df = student_data.loc[:, ~student_data.columns.str.contains('^Unnamed')]
                    st.dataframe(detailed_df, use_container_width=True)

    # --- Tab 4 ---
    with tab4:
        st.markdown("### 🚪 Dropouts Tracking")

        if dropout_df is not None and not dropout_df.empty:

            df = dropout_df.copy()

            header_row_idx = None
            for idx, row in df.iterrows():
                if 'Student Name' in row.values and 'Dropout Period' in row.values and 'Reason' in row.values:
                    header_row_idx = idx
                    break

            if header_row_idx is not None:
                df.columns = df.iloc[header_row_idx]
                df = df.iloc[header_row_idx + 1:]
                df = df.reset_index(drop=True)

            needed_cols = ["Student Name", "Dropout Period", "Reason", "Level"]
            df = df[[col for col in needed_cols if col in df.columns]]

            df = df[df["Student Name"].astype(str).str.strip() != ""]
            df = df[df["Reason"].astype(str).str.strip() != ""]

            if "Dropout Period" in df.columns:
                df["Dropout Period"] = pd.to_datetime(
                    df["Dropout Period"],
                    errors='coerce'
                ).dt.strftime('%b-%y')

            # ==================================================
            # ADDED: Level & Student Name Filters
            # - Level dropdown
            # - Student Name dropdown
            # - Student list updates based on selected Level
            # - Displayed table and CSV respect selected filters
            # ==================================================
            st.markdown("""
                <div style='background-color: #87cefa; padding: 6px; border-radius: 4px; text-align: center; margin-bottom: 15px;'>
                    <span style='color: black; font-weight: bold; font-size: 16px;'>🔍 Filter Dropout Data</span>
                </div>
            """, unsafe_allow_html=True)
            filter_col1, filter_col2 , spacer = st.columns([1, 1,1])
            #filter_col1, filter_col2 = st.columns(2)

            # Level Filter
            with filter_col1:
                if "Level" in df.columns:
                    level_options = ["All"] + sorted(
                        df["Level"].dropna().astype(str).unique().tolist()
                    )

                    selected_level = st.selectbox(
                        "Level",
                        options=level_options,
                        key="dropout_level"
                    )
                else:
                    selected_level = "All"

            # Apply Level Filter First
            filtered_df = df.copy()

            if selected_level != "All":
                filtered_df = filtered_df[
                    filtered_df["Level"].astype(str) == selected_level
                ]

            # Student Name Filter
            with filter_col2:
                if "Student Name" in filtered_df.columns:
                    student_options = ["All"] + sorted(
                        filtered_df["Student Name"]
                        .dropna()
                        .astype(str)
                        .unique()
                        .tolist()
                    )

                    selected_student = st.selectbox(
                        "Student Name",
                        options=student_options,
                        key="dropout_student"
                    )
                else:
                    selected_student = "All"

            # Apply Student Filter
            if selected_student != "All":
                filtered_df = filtered_df[
                    filtered_df["Student Name"].astype(str) == selected_student
                ]

            # Use filtered dataframe for display and download
            df = filtered_df

            st.dataframe(df, use_container_width=True)

            csv_data = df.to_csv(index=False)

            st.download_button(
                label="📥 Download Dropouts Data as CSV",
                data=csv_data,
                file_name=f"dropouts_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.csv",
                mime="text/csv"
            )

        else:
            st.warning("No dropout data found or the file is empty.")

    # --- Tab 5 ---
    with tab5:
        if tertiary_df is not None and not tertiary_df.empty:

            # ==========================================
            # 1. TOP SECTION: Horizontal Filters
            # ==========================================
            st.markdown("""
                <div style='background-color: #87cefa; padding: 6px; border-radius: 4px; text-align: center; margin-bottom: 15px;'>
                    <span style='color: black; font-weight: bold; font-size: 16px;'>🔍 Filter Tertiary Data</span>
                </div>
            """, unsafe_allow_html=True)

            def filter_df(exclude=None):
                temp = tertiary_df.copy()

                if exclude != "School" and st.session_state.get("t_school", "All") != "All":
                    temp = temp[temp["School"] == st.session_state.t_school]

                if exclude != "Course" and st.session_state.get("t_course", "All") != "All":
                    temp = temp[temp["Course"] == st.session_state.t_course]

                if exclude != "Student" and st.session_state.get("t_student", "All") != "All":
                    temp = temp[temp["Student"] == st.session_state.t_student]

                if exclude != "Year" and st.session_state.get("t_year", "All") != "All":
                    temp = temp[temp["Year"] == st.session_state.t_year]

                if exclude != "Specialization" and st.session_state.get("t_specialization", "All") != "All":
                    temp = temp[temp["Specialization"] == st.session_state.t_specialization]

                if exclude != "Student Status" and st.session_state.get("t_status", "All") != "All":
                    temp = temp[temp["Student Status"] == st.session_state.t_status]

                #if exclude != "Semester" and st.session_state.get("t_sem", "All") != "All":
                #    temp = temp[temp["Semester"] == st.session_state.t_sem]

                return temp


            f_col1, f_col2, f_col3, f_col4, f_col5, f_col6 = st.columns(6)

            with f_col1:
                school_options = ["All"] + sorted(
                    filter_df(exclude="School")["School"].dropna().astype(str).unique()
                )
                selected_school = st.selectbox(
                    "School",
                    school_options,
                    key="t_school"
                )

            with f_col2:
                course_options = ["All"] + sorted(
                    filter_df(exclude="Course")["Course"].dropna().astype(str).unique()
                )
                selected_course = st.selectbox(
                    "Course / Program",
                    course_options,
                    key="t_course"
                )

            with f_col3:
                specialization_options = ["All"] + sorted(
                    filter_df(exclude="Specialization")["Specialization"].dropna().astype(str).unique()
                )
                selected_specialization = st.selectbox(
                    "Specialization",
                    specialization_options,
                    key="t_specialization"
                )

            with f_col4:
                student_options = ["All"] + sorted(
                    filter_df(exclude="Student")["Student"].dropna().astype(str).unique()
                )
                selected_student = st.selectbox(
                    "Student Name",
                    student_options,
                    key="t_student"
                )

            with f_col5:
                year_options = ["All"] + sorted(
                    filter_df(exclude="Year")["Year"].dropna().astype(str).unique()
                )
                selected_year = st.selectbox(
                    "Year",
                    year_options,
                    key="t_year"
                )

            with f_col6:
                student_status_options = ["All"] + sorted(
                    filter_df(exclude="Student Status")["Student Status"].dropna().astype(str).unique()
                )
                selected_status = st.selectbox(
                    "Student Status",
                    student_status_options,
                    key="t_status"
                )

            t_filtered = filter_df()

            st.markdown("---")

            # ==========================================
            # 2. METRICS SECTION (Full Width - 4 Metrics)
            # ==========================================
            # Smarter categorization logic using the 'Result' column generated during parsing
            def categorize_status(row):
                res = str(row.get('Result', '')).upper().strip()
                if res == 'PASS':
                    return 'Passed'
                elif res == 'FAIL':
                    return 'Failed'
                elif res in ['MISSING', 'SPECIAL']:
                    return 'Pending'

            t_filtered['Status_Category'] = t_filtered.apply(categorize_status, axis=1)

            print(len(list(t_filtered['Student'].unique())))

            total_units = len(t_filtered)
            passed_count = len(t_filtered[t_filtered['Status_Category'] == 'Passed'])
            failed_count = len(t_filtered[t_filtered['Status_Category'] == 'Failed'])
            pending_count = len(t_filtered[t_filtered['Status_Category'] == 'Pending'])
            student_count = len(list(t_filtered['Student'].unique()))

            t_col1, t_col2, t_col3, t_col4, t_col5 = st.columns(5)

            with t_col1:
                st.markdown('<div class="metric-header" style="background-color: #ffa500;">Student Count</div>', unsafe_allow_html=True)
                st.markdown(f'<div class="metric-card"><div class="metric-value" style="color:#856404;">{student_count}</div></div>', unsafe_allow_html=True)
            with t_col2:
                st.markdown('<div class="metric-header">Total Units Taken</div>', unsafe_allow_html=True)
                st.markdown(f'<div class="metric-card"><div class="metric-value">{total_units}</div></div>', unsafe_allow_html=True)
            with t_col3:
                st.markdown('<div class="metric-header" style="background-color: #d4edda;">Units Passed</div>', unsafe_allow_html=True)
                st.markdown(f'<div class="metric-card"><div class="metric-value" style="color:#155724;">{passed_count}</div></div>', unsafe_allow_html=True)
            with t_col4:
                st.markdown('<div class="metric-header" style="background-color: #f8d7da;">Units Failed</div>', unsafe_allow_html=True)
                st.markdown(f'<div class="metric-card"><div class="metric-value" style="color:#721c24;">{failed_count}</div></div>', unsafe_allow_html=True)
            with t_col5:
                st.markdown('<div class="metric-header" style="background-color: #fff3cd;">Units Missing/Special</div>', unsafe_allow_html=True)
                st.markdown(f'<div class="metric-card"><div class="metric-value" style="color:#856404;">{pending_count}</div></div>', unsafe_allow_html=True)


            st.markdown("---")

            # ==========================================
            # 3. CHARTS SECTION (Full Width)
            # ==========================================
            chart_col1, chart_col2 = st.columns(2)

            if "Grade" in t_filtered.columns:
                chart_data = t_filtered.dropna(subset=['Grade']).copy()
                if not chart_data.empty:
                    grade_order = ["A", "B", "C", "D", "E", "F", "PASS", "FAIL", "NOT AVAILABLE", "NOT APPEARED"]
                    fig_dist = px.histogram(
                        chart_data, x="Year", color="Grade",
                        title="Grade Distribution by Year", barmode="group",
                        category_orders={"Grade": grade_order},
                        color_discrete_sequence=px.colors.qualitative.Pastel
                    )
                    fig_dist.update_layout(xaxis_title="Year", yaxis_title="Number of Units", height=450)
                    chart_col1.plotly_chart(fig_dist, use_container_width=True)
                else:
                    chart_col1.info("No graded units available for distribution chart based on current filters.")

                status_counts = t_filtered['Status_Category'].value_counts()

                fig_pie = px.pie(
                    values=status_counts.values,
                    names=status_counts.index,
                    title="Overall Unit Status Breakdown",
                    color=status_counts.index,
                    color_discrete_map={"Passed": "#66b3ff", "Failed": "#ff9999", "Pending": "#ffcc99"}
                )
                fig_pie.update_layout(height=450)
                chart_col2.plotly_chart(fig_pie, use_container_width=True)

            st.markdown("---")

            # ==========================================
            # 3b. PERFORMANCE INSIGHTS (grade-point analysis)
            # ==========================================
            render_tertiary_insights(t_filtered)

            st.markdown("---")

            # ==========================================
            # 4. DATA TABLES SECTION (Separated)
            # ==========================================
            full_display_cols = [col for col in ['Student', 'School', 'Course', 'Specialization', 'Student Status', 'Year', 'Semester', 'Code', 'Unit Name', 'Grade', 'Result'] if col in t_filtered.columns]
            table_config = {
                "School": st.column_config.TextColumn("School", width="medium"),
                "Course": st.column_config.TextColumn("Course", width="medium"),
                "Unit Name": st.column_config.TextColumn("Unit Name", width="medium")
            }

            # --- TABLE 1: MISSING / PENDING ---
            st.markdown("#### ⏳ Missing/Special Units")
            pending_df = t_filtered[t_filtered['Status_Category'] == 'Pending'].sort_values(by='Result', ascending=False)
            if not pending_df.empty:
                st.warning(f"Found {len(pending_df)} units where results are not available.These may require follow-up.")
                st.dataframe(pending_df[full_display_cols], use_container_width=True, hide_index=True, height=250, column_config=table_config)
            else:
                st.success("All grades are accounted for! 🎉")

            st.markdown("<br>", unsafe_allow_html=True)

            # --- TABLE 2: FAILED ---
            st.markdown("#### Failed Units ")
            failed_df = t_filtered[t_filtered['Status_Category'] == 'Failed']
            if not failed_df.empty:
                st.error(f"Found {len(failed_df)} failed units that may require retakes.")
                st.dataframe(failed_df[full_display_cols], use_container_width=True, hide_index=True, height=250, column_config=table_config)
            else:
                st.success("No failed units detected! 🎉")

            st.markdown("<br>", unsafe_allow_html=True)

            # --- TABLE 3: PASSED ---
            st.markdown("#### ✅ Passed Units")
            passed_df = t_filtered[t_filtered['Status_Category'] == 'Passed']
            if not passed_df.empty:
                st.dataframe(passed_df[full_display_cols], use_container_width=True, hide_index=True, height=400, column_config=table_config)
            else:
                st.info("No passed units to display based on current filters.")

            st.markdown("<br>", unsafe_allow_html=True)
            if st.button("📥 Download Filtered Tertiary Data as CSV"):
                csv_tertiary = t_filtered[full_display_cols].to_csv(index=False)
                st.download_button(label="Download CSV", data=csv_tertiary, file_name=f"tertiary_data_filtered_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.csv", mime="text/csv")
        else:
            st.warning("⚠️ No Tertiary Data found. Please check your data source connection.")

    # --- Tab 6 ---
    with tab6:
        st.markdown("### 📇 Student Contact Information")

        if student_contact_df is not None and not student_contact_df.empty:
            contact_df = student_contact_df.copy()
            contact_df.columns = contact_df.columns.astype(str).str.strip()
            if "Name" not in contact_df.columns:
                st.error("The contact information file must include a `Name` column.")
            else:
                contact_df = contact_df.dropna(how="all").copy()
                contact_df["Name"] = contact_df["Name"].astype("string").str.strip()
                contact_df = contact_df[
                    contact_df["Name"].notna() & contact_df["Name"].ne("")
                ]

                if "Timestamp" in contact_df.columns:
                    contact_df["_submitted_at"] = pd.to_datetime(
                        contact_df["Timestamp"], errors="coerce"
                    )
                    contact_df = contact_df.sort_values(
                        "_submitted_at", ascending=False, na_position="last"
                    )
                    contact_df = contact_df.drop_duplicates(
                        subset="Name", keep="first"
                    ).drop(columns="_submitted_at")
                else:
                    contact_df = contact_df.drop_duplicates(
                        subset="Name", keep="last"
                    )

                contact_df = contact_df.rename(
                    columns={"Name": "Student", "Timestamp": "Last updated on"}
                )
                st.metric("Students with contact records", len(contact_df))
                st.caption(
                    "Only the latest submission is shown when a student has multiple entries."
                )

                selected_contact_student = st.selectbox(
                    "Select a student",
                    options=["All students"] + sorted(
                        contact_df["Student"].astype(str).unique().tolist()
                    ),
                    key="contact_information_student",
                )
                search_term = st.text_input(
                    "Search by student, email, phone, or school",
                    key="contact_information_search",
                ).strip()
                display_contacts = contact_df
                if selected_contact_student != "All students":
                    display_contacts = display_contacts[
                        display_contacts["Student"] == selected_contact_student
                    ]
                if search_term:
                    searchable_columns = [
                        column
                        for column in ["Student", "Email", "Phone number", "School"]
                        if column in contact_df.columns
                    ]
                    matches = display_contacts[searchable_columns].astype("string").apply(
                        lambda column: column.str.contains(
                            search_term, case=False, na=False
                        )
                    ).any(axis=1)
                    display_contacts = display_contacts[matches]

                if display_contacts.empty:
                    st.info("No contact records match the selected filters.")
                elif selected_contact_student != "All students":
                    student_contact = display_contacts.iloc[0]
                    expected_grad_field = next(
                        (
                            col for col in display_contacts.columns
                            if "expected graduation" in str(col).lower()
                            or "graduation" in str(col).lower()
                        ),
                        None,
                    )
                    graduation_info = determine_graduation_status(
                        student_contact[expected_grad_field] if expected_grad_field else None
                    )

                    st.subheader(f"👤 {selected_contact_student}")
                    st.markdown(
                        f"""
                        <div style="background-color:{graduation_info['bg_color']}; border: 1px solid rgba(15, 23, 42, 0.08); border-left: 6px solid {graduation_info['color']}; border-radius: 12px; padding: 16px 18px; margin-bottom: 18px; box-shadow: 0 2px 8px rgba(15, 23, 42, 0.06);">
                            <div style="display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap;">
                                <div>
                                    <div style="font-size: 11px; letter-spacing: 0.08em; text-transform: uppercase; color: #475569; font-weight: 700;">Graduation status</div>
                                    <div style="font-size: 1.15rem; font-weight: 700; color: {graduation_info['color']}; margin-top: 4px;">{graduation_info['icon']} {graduation_info['status']}</div>
                                </div>
                                <div style="padding: 8px 12px; background-color: {graduation_info['color']}; color: white; border-radius: 999px; font-size: 0.9rem; font-weight: 700;">
                                    {graduation_info['formatted']}
                                </div>
                            </div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )

                    if graduation_info["status"] == "Please correct the graduation date format":
                        st.caption(
                            "Expected graduation date is incomplete or not in a standard month-year format. Please update it to a format like 'December 2026' or '21 August 2026'."
                        )

                    field_icons = {
                        "student": "👤",
                        "name": "👤",
                        "last updated on": "🕒",
                        "email": "✉️",
                        "school": "🏫",
                        "course": "🎓",
                        "expected graduation (e.g. december/july)": "📅",
                        "expected graduation": "📅",
                        "graduation": "📅",
                        "phone number": "📞",
                        "linkedin profile": "🔗",
                        "updated academic planner link": "🗓️",
                        "cv link on google drive": "📄",
                        "e-portfolio link": "🗂️",
                    }
                    link_fields = {
                        "linkedin profile",
                        "updated academic planner link",
                        "cv link on google drive",
                        "e-portfolio link",
                    }

                    for start in range(0, len(display_contacts.columns), 3):
                        field_columns = st.columns(3)
                        for offset, field in enumerate(
                            display_contacts.columns[start:start + 3]
                        ):
                            with field_columns[offset]:
                                with st.container(border=True):
                                    field_name = str(field).strip()
                                    normalized_field = field_name.casefold()
                                    icon = field_icons.get(normalized_field, "📌")
                                    st.markdown(f"**{icon} {field_name}**")

                                    value = student_contact[field]
                                    if pd.isna(value) or not str(value).strip():
                                        st.caption("Not provided")
                                    elif (
                                        normalized_field in link_fields
                                        and str(value).strip().lower().startswith(
                                            ("https://", "http://")
                                        )
                                    ):
                                        st.link_button("Open link", str(value).strip())
                                    else:
                                        st.write(str(value).strip())
                else:
                    st.dataframe(
                        display_contacts,
                        use_container_width=True,
                        hide_index=True,
                    )

    # --- Tab 7 ---
    with tab7:
        st.markdown(
            """
            <div style="background: linear-gradient(135deg, #1d4ed8 0%, #7c3aed 55%, #db2777 100%);
                        border-radius: 18px; padding: 24px 28px; margin-bottom: 18px;
                        box-shadow: 0 8px 24px rgba(76, 29, 149, 0.18); color: white;">
                <div style="font-size: 0.78rem; font-weight: 800; letter-spacing: 0.12em;
                            text-transform: uppercase; opacity: 0.82;">SAM Elimu Community</div>
                <div style="font-size: 1.8rem; font-weight: 800; margin-top: 5px;">🎓 Alumni Directory</div>
                <div style="font-size: 0.95rem; margin-top: 7px; opacity: 0.9;">
                    Celebrating students who have completed their expected graduation journey.
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if student_contact_df is None or student_contact_df.empty:
            st.info("No student contact records are available yet.")
        else:
            alumni_source = student_contact_df.copy()
            alumni_source.columns = alumni_source.columns.astype(str).str.strip()

            if "Name" not in alumni_source.columns:
                st.error("The contact information file must include a `Name` column.")
            else:
                alumni_source = alumni_source.dropna(how="all").copy()
                alumni_source["Name"] = alumni_source["Name"].astype("string").str.strip()
                alumni_source = alumni_source[
                    alumni_source["Name"].notna() & alumni_source["Name"].ne("")
                ]

                if "Timestamp" in alumni_source.columns:
                    alumni_source["_submitted_at"] = pd.to_datetime(
                        alumni_source["Timestamp"], errors="coerce"
                    )
                    alumni_source = alumni_source.sort_values(
                        "_submitted_at", ascending=False, na_position="last"
                    )
                    alumni_source = alumni_source.drop_duplicates(
                        subset="Name", keep="first"
                    ).drop(columns="_submitted_at")
                else:
                    alumni_source = alumni_source.drop_duplicates(
                        subset="Name", keep="last"
                    )

                alumni_source = alumni_source.rename(
                    columns={"Name": "Student", "Timestamp": "Last updated on"}
                )
                graduation_field = next(
                    (
                        column for column in alumni_source.columns
                        if "expected graduation" in str(column).lower()
                        or "graduation" in str(column).lower()
                    ),
                    None,
                )

                if graduation_field is None:
                    st.error(
                        "The contact information file must include an expected graduation date column."
                    )
                else:
                    graduation_details = alumni_source[graduation_field].apply(
                        determine_graduation_status
                    )
                    alumni_df = alumni_source[
                        graduation_details.apply(
                            lambda details: details["status"] == "Graduated"
                        )
                    ].copy()

                    alumni_df["Graduation date"] = graduation_details.loc[
                        alumni_df.index
                    ].apply(lambda details: details["formatted"])
                    alumni_df["Graduation status"] = "Graduated"

                    if alumni_df.empty:
                        st.info("No graduated students found in the latest contact records.")
                    else:
                        parsed_graduation_dates = pd.to_datetime(
                            alumni_df["Graduation date"],
                            format="%B %Y",
                            errors="coerce",
                        )
                        latest_graduation = parsed_graduation_dates.max()
                        latest_graduation_label = (
                            latest_graduation.strftime("%B %Y")
                            if pd.notna(latest_graduation)
                            else "N/A"
                        )
                        school_count = (
                            alumni_df["School"].dropna().astype(str).str.strip().ne("").nunique()
                            if "School" in alumni_df.columns
                            else 0
                        )

                        metric_cards = [
                            ("🎓", "Graduated students", len(alumni_df), "#1d4ed8"),
                            ("🏫", "Schools represented", school_count, "#7c3aed"),
                            ("📅", "Latest graduation", latest_graduation_label, "#db2777"),
                        ]
                        metric_columns = st.columns(3)
                        for column, (icon, label, value, accent) in zip(
                            metric_columns, metric_cards
                        ):
                            with column:
                                st.markdown(
                                    f"""
                                    <div style="background: white; border: 1px solid #e2e8f0;
                                                border-top: 4px solid {accent}; border-radius: 14px;
                                                padding: 16px 18px; min-height: 108px;
                                                box-shadow: 0 4px 14px rgba(15, 23, 42, 0.06);">
                                        <div style="font-size: 1.35rem;">{icon}</div>
                                        <div style="font-size: 0.78rem; color: #64748b;
                                                    text-transform: uppercase; letter-spacing: 0.06em;
                                                    font-weight: 700; margin-top: 5px;">{label}</div>
                                        <div style="font-size: 1.45rem; color: #0f172a;
                                                    font-weight: 800; margin-top: 4px;">{value}</div>
                                    </div>
                                    """,
                                    unsafe_allow_html=True,
                                )

                        st.markdown("<br>", unsafe_allow_html=True)
                        st.markdown(
                            "#### 🔎 Find an alumnus",
                            help="Search the latest contact record for each student.",
                        )
                        filter_columns = st.columns([3, 1])
                        with filter_columns[0]:
                            alumni_search = st.text_input(
                                "Search alumni",
                                placeholder="Name, school, course, email, or phone",
                                key="alumni_search",
                            ).strip()

                        school_options = ["All schools"]
                        if "School" in alumni_df.columns:
                            school_options += sorted(
                                alumni_df["School"].dropna().astype(str).str.strip()
                                .loc[lambda values: values != ""].unique().tolist()
                            )
                        with filter_columns[1]:
                            selected_alumni_school = st.selectbox(
                                "School",
                                options=school_options,
                                key="alumni_school",
                            )

                        filtered_alumni = alumni_df
                        if selected_alumni_school != "All schools":
                            filtered_alumni = filtered_alumni[
                                filtered_alumni["School"].astype(str).str.strip()
                                == selected_alumni_school
                            ]
                        if alumni_search:
                            searchable_columns = [
                                column
                                for column in [
                                    "Student", "School", "Course", "Email",
                                    "Phone number",
                                ]
                                if column in filtered_alumni.columns
                            ]
                            if searchable_columns:
                                matches = filtered_alumni[searchable_columns].astype(
                                    "string"
                                ).apply(
                                    lambda column: column.str.contains(
                                        alumni_search, case=False, na=False
                                    )
                                ).any(axis=1)
                                filtered_alumni = filtered_alumni[matches]

                        st.markdown(
                            f"**Showing {len(filtered_alumni)} of {len(alumni_df)} alumni**"
                        )
                        if filtered_alumni.empty:
                            st.info("No alumni match the selected filters.")
                        else:
                            table_alumni = filtered_alumni.copy()
                            table_alumni["_graduation_sort"] = pd.to_datetime(
                                table_alumni["Graduation date"],
                                format="%B %Y",
                                errors="coerce",
                            )
                            table_alumni = table_alumni.sort_values(
                                ["_graduation_sort", "Student"],
                                ascending=[False, True],
                            ).drop(columns="_graduation_sort")

                            preferred_columns = [
                                "Student",
                                "Graduation date",
                                "Graduation status",
                                "School",
                                "Course",
                                "Email",
                                "Phone number",
                                "LinkedIn profile",
                            ]
                            table_alumni = table_alumni[
                                [
                                    column for column in preferred_columns
                                    if column in table_alumni.columns
                                ]
                            ]

                            table_config = {
                                "Student": st.column_config.TextColumn(
                                    "Student", width="large"
                                ),
                                "Graduation date": st.column_config.TextColumn(
                                    "Graduation date", width="medium"
                                ),
                                "Graduation status": st.column_config.TextColumn(
                                    "Status", width="small"
                                ),
                                "School": st.column_config.TextColumn(
                                    "School", width="medium"
                                ),
                                "Course": st.column_config.TextColumn(
                                    "Course", width="medium"
                                ),
                                "Email": st.column_config.TextColumn(
                                    "Email", width="large"
                                ),
                                "Phone number": st.column_config.TextColumn(
                                    "Phone", width="medium"
                                ),
                            }
                            if "LinkedIn profile" in table_alumni.columns:
                                table_config["LinkedIn profile"] = (
                                    st.column_config.LinkColumn(
                                        "LinkedIn",
                                        display_text="Open profile",
                                    )
                                )

                            st.dataframe(
                                table_alumni,
                                use_container_width=True,
                                hide_index=True,
                                height=min(420, 38 * len(table_alumni) + 42),
                                column_config=table_config,
                            )

                            st.download_button(
                                "📥 Download alumni list",
                                data=filtered_alumni.to_csv(index=False),
                                file_name="alumni_list.csv",
                                mime="text/csv",
                                use_container_width=True,
                            )

                        st.caption(
                            "Only the latest contact submission is shown for each student."
                        )
