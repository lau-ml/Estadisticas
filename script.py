import datetime
import re
import os.path
import csv
import glob

import pandas as pd

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google.oauth2 import service_account
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

# Si modificas estos alcances, elimina el archivo token.json.
SCOPES = ['https://www.googleapis.com/auth/calendar.readonly']

def get_calendar_service():
    creds = None
    if os.path.exists('token.json'):
        creds = Credentials.from_authorized_user_file('token.json', SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file('credentials.json', SCOPES)
            creds = flow.run_local_server(port=0)
        with open('token.json', 'w') as token:
            token.write(creds.to_json())

    return build('calendar', 'v3', credentials=creds)

def extraer_profesional(descripcion):
    if not descripcion:
        return "No especificado"
    
    # Busca "PROFESIONAL:" o "ORGANIZA:" seguido de cualquier texto hasta el fin de línea
    # El flag re.IGNORECASE permite capturar "profesional", "Profesional", "organiza", "Organiza", etc.
    match = re.search(r'(?:PROFESIONAL|ORGANIZA):\s*(.*)', descripcion, re.IGNORECASE)
    return match.group(1).strip() if match else "No encontrado en descripción"

def extraer_profesional_obs(obs):
    """Extrae el nombre del profesional del campo Obs de la agenda de Salud Mental.

    El campo puede empezar con 'citada/citado', 'control', o directamente con el apellido/título.
    Siempre busca un patrón 'Dr./Dra./Lic. Apellido'.
    """
    if not obs or (isinstance(obs, float)):
        return "No especificado"

    obs_str = str(obs).strip()

    # Busca el primer título profesional seguido de apellido
    match = re.search(r'((?:Dr[a]?\.|Lic\.)\s+\w+)', obs_str, re.IGNORECASE)
    if match:
        return match.group(1)

    return "No especificado"


def procesar_detalle_agendas(fecha_inicio_dt, fecha_fin_dt):
    """Lee el archivo de detalle de agendas más reciente y exporta los turnos
    de Salud Mental con el profesional extraído del campo Obs."""

    archivos = sorted(glob.glob('*DETALLE DE AGENDAS*.xlsx'))
    if not archivos:
        print('No se encontró archivo de detalle de agendas.')
        return

    archivo = archivos[-1]
    print(f'Procesando archivo: {archivo}')

    df = pd.read_excel(archivo)

    df_sm = df[df['AGENDA'] == 'Salud Mental Telesalud'].copy()

    df_sm['fecha_dt'] = pd.to_datetime(df_sm['Fecha_Turno'])
    # Incluye también turnos futuros ya cargados en el sistema
    df_sm = df_sm[df_sm['fecha_dt'] >= fecha_inicio_dt]

    df_sm['PROFESIONAL_OBS'] = df_sm['Obs'].apply(extraer_profesional_obs)

    salida = 'turnos_salud_mental_detalle.csv'
    df_sm[['Fecha_Turno', 'AGENDA', 'Pacinte', 'Obs', 'PROFESIONAL_OBS', 'Estado']].to_csv(
        salida, index=False, encoding='utf-8'
    )

    print(f'Se exportaron {len(df_sm)} turnos de Salud Mental a {salida}')


def buscar_turnos_salud_mental():
    service = get_calendar_service()

    # Definir rango de búsqueda: desde 11/03/2026 hasta hoy
    fecha_inicio_dt = datetime.datetime(2026, 3, 11, 0, 0, 0)
    fecha_fin_dt = datetime.datetime.utcnow().replace(hour=23, minute=59, second=59)
    fecha_inicio = fecha_inicio_dt.isoformat() + 'Z'
    fecha_fin = fecha_fin_dt.isoformat() + 'Z'
    print(f'Buscando eventos con "Salud Mental" desde: {fecha_inicio} hasta: {fecha_fin}')

    # 'q' busca el texto en título y descripción
    events_result = service.events().list(
        calendarId='primary', 
        timeMin=fecha_inicio,
        timeMax=fecha_fin,
        maxResults=50, 
        singleEvents=True,
        orderBy='startTime',
        q='Salud Mental' 
    ).execute()
    
    events = events_result.get('items', [])

    if not events:
        print('No se encontraron eventos.')
        return

    # Exportar a CSV
    with open('turnos_salud_mental.csv', 'w', newline='', encoding='utf-8') as csvfile:
        fieldnames = ['FECHA', 'TÍTULO', 'PROFESIONAL/ORGANIZA']
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        
        writer.writeheader()
        
        for event in events:
            titulo = event.get('summary', 'Sin título')
            
            # Filtro estricto: solo si "Salud Mental" está en el título
            if "Salud Mental" in titulo:
                inicio = event['start'].get('dateTime', event['start'].get('date'))
                descripcion = event.get('description', '')
                
                profesional = extraer_profesional(descripcion)
                
                writer.writerow({
                    'FECHA': inicio,
                    'TÍTULO': titulo,
                    'PROFESIONAL/ORGANIZA': profesional
                })
    
    print(f'Se exportaron {sum(1 for e in events if "Salud Mental" in e.get("summary", ""))} eventos a turnos_salud_mental.csv')

    procesar_detalle_agendas(fecha_inicio_dt, fecha_fin_dt)

if __name__ == '__main__':
    buscar_turnos_salud_mental()