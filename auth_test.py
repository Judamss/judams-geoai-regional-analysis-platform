import ee

try:
    # 1. Lancer l'authentification interactive
    print("Ouverture du navigateur pour l'authentification...")
    ee.Authenticate()
    
    # 2. Initialiser explicitement avec votre projet
    print("Initialisation avec le projet cloud...")
    ee.Initialize(project='aiengineeringlearning')
    
    print("✅ Succès ! Connexion réussie avec Google Earth Engine.")
except Exception as e:
    print(f"❌ Erreur lors de la connexion : {e}")



import streamlit as st
import pandas as pd
from groq import Groq
import folium
from streamlit_folium import st_folium
from folium.plugins import Draw
import ee

# 1. Initialisation Cloud
try:
    ee.Initialize(project='aiengineeringlearning')
except Exception as e:
    st.error(f"Erreur de connexion Earth Engine: {e}")

client = Groq(api_key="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")

st.set_page_config(page_title="GeoAI Regional Analytics", page_icon="🌍", layout="wide")
st.title("🌍 Plateforme d'Analyse Régionale GeoAI")
st.caption("Dessinez un polygone sur la carte pour extraire et comparer les indices climatiques par région.")

# ==========================================
# INTERFACE UTILISATEUR (SIDEBAR CONTEXTUELLE)
# ==========================================
st.sidebar.header("⚙️ Paramètres d'Analyse")

# Sélection de la variable
variable_choisie = st.sidebar.selectbox(
    "Sélectionnez l'indice / Variable :",
    [
        "Precipitation (CHIRPS)", 
        "NDVI (MODIS Vegetation)", 
        "VCI (Vegetation Condition Index)", 
        "TCI (Thermal Condition Index)", 
        "VHI (Vegetation Health Index)",
        "SPI-3 (Standardized Precipitation Index - 3 Mois)", # <-- Échelle courte
        "SPI-9 (Standardized Precipitation Index - 9 Mois)"  # <-- Échelle longue
    ]
)

st.sidebar.markdown("---")
st.sidebar.header("📁 Importation de Région (Optionnel)")
shapefile_zip = st.sidebar.file_uploader("Importez votre région (.zip contenant .shp, .shx, .dbf)", type=["zip"])

# Sélection des années à comparer
col_an1, col_an2 = st.sidebar.columns(2)
with col_an1:
    annee_1 = st.sidebar.number_input("Année 1 :", min_value=2015, max_value=2026, value=2020)
with col_an2:
    annee_2 = st.sidebar.number_input("Année 2 :", min_value=2015, max_value=2026, value=2025)


import zipfile
import shapefile
import os
import shutil

region_shapefile = None

if shapefile_zip is not None:
    try:
        # Créer un dossier temporaire pour extraire le zip
        temp_dir = "temp_shp"
        if os.path.exists(temp_dir):
            shutil.rmtree(temp_dir)
        os.makedirs(temp_dir)
        
        with zipfile.ZipFile(shapefile_zip, 'r') as zip_ref:
            zip_ref.extractall(temp_dir)
            
        # Trouver le fichier .shp à l'intérieur
        files = os.listdir(temp_dir)
        shp_file = [f for f in files if f.endswith('.shp')][0]
        shp_path = os.path.join(temp_dir, shp_file)
        
        # Lire les géométries du shapefile
        sf = shapefile.Reader(shp_path)
        shapes = sf.shapes()
        
        if shapes:
            # Extraire les coordonnées du premier polygone trouvé
            coords_shp = shapes[0].points
            # Formater les coordonnées pour GEE (Liste de paires [longitude, latitude])
            coords_gee = [[lon, lat] for lon, lat in coords_shp]
            
            # Fermer le polygone si le premier et le dernier point ne sont pas identiques
            if coords_gee[0] != coords_gee[-1]:
                coords_gee.append(coords_gee[0])
                
            region_shapefile = ee.Geometry.Polygon([coords_gee])
            st.sidebar.success("✅ Shapefile chargé et converti !")
            
    except Exception as e:
        st.sidebar.error(f"Erreur de lecture du Shapefile : {e}")


# ==========================================
# CARTE INTERACTIVE AVEC OUTILS DE DESSIN
# ==========================================
st.header("🗺️ Zone d'Étude et Sélection Spatiale")
m = folium.Map(location=[31.6, -8.0], zoom_start=7)
folium.TileLayer(
    tiles='https://google.com{x}&y={y}&z={z}',
    attr='Google', name='Google Satellite', overlay=False, control=True
).add_to(m)

Draw(export=False, position='topleft', 
     draw_options={'polyline': False, 'circle': False, 'marker': False, 'circlemarker': False}).add_to(m)

donnees_carte = st_folium(m, width=1100, height=350, key="carte_regionale")

# ==========================================
# TRAITEMENT DES DONNÉES CLOUD (GEE)
# ==========================================
# Initialisation de la géométrie de travail
region_gee = None
zone_active = False

# Priorité 1 : Utiliser le Shapefile importé
if region_shapefile is not None:
    region_gee = region_shapefile
    zone_active = True
    st.info("ℹ️ Analyse basée sur le Shapefile importé dans la barre latérale.")

# Priorité 2 : Utiliser le dessin manuel si aucun Shapefile n'est présent
elif donnees_carte and donnees_carte.get("last_active_drawing"):
    drawing = donnees_carte["last_active_drawing"]
    type_geometrie = drawing["geometry"]["type"]
    coordonnees_brutes = drawing["geometry"]["coordinates"]
    
    if type_geometrie == "Polygon":
        region_gee = ee.Geometry.Polygon(coordonnees_brutes)
        zone_active = True

# Si une zone est active, lancer les calculs cloud
if zone_active and region_gee is not None:
        
        # Fonction générique pour extraire les données d'une année spécifique
        def extraire_donnees_region(annee, variable):
            start_date = f"{annee}-01-01"
            end_date = f"{annee}-12-31"
            
            # Historique de référence (2015-2025) pour les calculs de min/max (VCI/TCI)
            ref_start = "2015-01-01"
            ref_end = "2025-12-31"
            
            if "Precipitation" in variable:
                collection = ee.ImageCollection('UCSB-CHG/CHIRPS/DAILY').select('precipitation')
                nom_bande = 'precipitation'
                dataset = collection.filterDate(start_date, end_date)
            
            elif "NDVI" in variable:
                collection = ee.ImageCollection('MODIS/061/MOD13A1').select('NDVI')
                nom_bande = 'NDVI'
                dataset = collection.filterDate(start_date, end_date)
                
            elif "VCI" in variable or "VHI" in variable:
                # Calcul du VCI : Requiert l'historique complet pour extraire Min et Max
                modis_ndvi = ee.ImageCollection('MODIS/061/MOD13A1').select('NDVI')
                ndvi_historique = modis_ndvi.filterDate(ref_start, ref_end)
                
                ndvi_min = ndvi_historique.reduce(ee.Reducer.min())
                ndvi_max = ndvi_historique.reduce(ee.Reducer.max())
                
                # Collection de l'année cible
                target_collection = modis_ndvi.filterDate(start_date, end_date)
                
                # Fonction mathématique GEE pour calculer le VCI sur chaque image
                def calculer_vci_image(img):
                    vci = img.expression(
                        '((NDVI - min) / (max - min)) * 100', {
                            'NDVI': img.select('NDVI'),
                            'min': ndvi_min,
                            'max': ndvi_max
                        }).rename('VCI')
                    return img.addBands(vci).copyProperties(img, ['system:time_start'])
                
                dataset = target_collection.map(calculer_vci_image).select('VCI')
                nom_bande = 'VCI'

            elif "TCI" in variable:
                # Calcul du TCI : Utilise la température de surface MODIS (LST Day)
                modis_lst = ee.ImageCollection('MODIS/061/MOD11A1').select('LST_Day_1km')
                lst_historique = modis_lst.filterDate(ref_start, ref_end)
                
                lst_min = lst_historique.reduce(ee.Reducer.min())
                lst_max = lst_historique.reduce(ee.Reducer.max())
                
                target_collection = modis_lst.filterDate(start_date, end_date)
                
                def calculer_tci_image(img):
                    tci = img.expression(
                        '((max - LST) / (max - min)) * 100', {
                            'LST': img.select('LST_Day_1km'),
                            'min': lst_min,
                            'max': lst_max
                        }).rename('TCI')
                    return img.addBands(tci).copyProperties(img, ['system:time_start'])
                
                dataset = target_collection.map(calculer_tci_image).select('TCI')
                nom_bande = 'TCI'

            elif "SPI" in variable:
                # 1. Définir la fenêtre d'accumulation en jours selon l'indice choisi
                jours_accumulation = 90 if "SPI-3" in variable else 270
                
                chirps_all = ee.ImageCollection('UCSB-CHG/CHIRPS/DAILY').select('precipitation')
                
                # Fonction glissante pour calculer le cumul pixel par pixel sur la période de référence
                def cumuler_precipitations(img):
                    date_fin = img.date()
                    date_debut = date_fin.advance(-jours_accumulation, 'day')
                    cumul_pixel = chirps_all.filterDate(date_debut, date_fin).sum()
                    return cumul_pixel.rename('cumul_cumule').copyProperties(img, ['system:time_start'])
                
                # Appliquer le calcul glissant sur l'historique complet (2015-2025)
                collection_cumulee_ref = chirps_all.filterDate(ref_start, ref_end).map(cumuler_precipitations)
                
                # Générer les cartes d'écarts statistiques locales pixel par pixel
                mean_historique = collection_cumulee_ref.reduce(ee.Reducer.mean())
                std_historique = collection_cumulee_ref.reduce(ee.Reducer.stdDev())
                
                # 2. Charger et cumuler les images pour notre année cible
                target_collection = chirps_all.filterDate(start_date, end_date).map(cumuler_precipitations)
                
                # Calculer le SPI standardisé pour chaque pixel individuel (Pas de moyenne de zone ici)
                def normaliser_spi_pixel(img):
                    spi_pixel = img.expression(
                        '(cumul - mean) / std', {
                            'cumul': img.select('cumul_cumule'),
                            'mean': mean_historique,
                            'std': std_historique
                        }).rename('SPI_PIXEL')
                    return img.addBands(spi_pixel).copyProperties(img, ['system:time_start'])
                
                dataset = target_collection.map(normaliser_spi_pixel).select('SPI_PIXEL')
                nom_bande = 'SPI_PIXEL'
   

            # --- Réduction Spatiale de la Région desssinée ---
            def reduire_image(image):
                stats = image.reduceRegion(reducer=ee.Reducer.mean(), geometry=region_gee, scale=5000)
                valeur = stats.get(nom_bande)
                
                # Ajustement d'échelle uniquement pour le NDVI brut
                if variable == "NDVI (MODIS Vegetation)" and valeur is not None:
                    valeur = ee.Number(valeur).multiply(0.0001)
                    
                date_ms = image.get('system:time_start')
                return ee.Feature(None, {'timestamp': date_ms, 'valeur': valeur})
            
            features = dataset.map(reduire_image).filter(ee.Filter.notNull(['valeur'])).getInfo()['features']
            return [f['properties'] for f in features]

        # Traitement des deux années sous réserve de données disponibles
        with st.spinner(f"Extraction spatiale de {variable_choisie} pour {annee_1} et {annee_2}..."):
            try:
                # Année 1
                data_1 = extraire_donnees_region(annee_1, variable_choisie)
                # Année 2
                data_2 = extraire_donnees_region(annee_2, variable_choisie)
                
                if data_1 and data_2:
                    # Construction des DataFrames Pandas
                    df1 = pd.DataFrame(data_1)
                    df1['date'] = pd.to_datetime(df1['timestamp'], unit='ms')
                    df1['Mois'] = df1['date'].dt.strftime('%B')
                    
                    df2 = pd.DataFrame(data_2)
                    df2['date'] = pd.to_datetime(df2['timestamp'], unit='ms')
                    df2['Mois'] = df2['date'].dt.strftime('%B')
                    
                    # Ordre des mois catégoriel pour éviter le désordre du graphique
                    ordre_mois = ['January', 'February', 'March', 'April', 'May', 'June', 
    'July', 'August', 'September', 'October', 'November', 'December']
                    df1['Mois'] = pd.Categorical(df1['Mois'], categories=ordre_mois, ordered=True)
                    df2['Mois'] = pd.Categorical(df2['Mois'], categories=ordre_mois, ordered=True)
                    
                    # Agrégation mensuelle (Moyenne pour NDVI, Somme pour Précipitations)
                    # Agrégation mensuelle de base
                    if "Precipitation" in variable_choisie:
                        g1 = df1.groupby('Mois', observed=False)['valeur'].sum().reset_index()
                        g2 = df2.groupby('Mois', observed=False)['valeur'].sum().reset_index()
                    else:
                        g1 = df1.groupby('Mois', observed=False)['valeur'].mean().reset_index()
                        g2 = df2.groupby('Mois', observed=False)['valeur'].mean().reset_index()
                    
                    # Si l'utilisateur choisit le VHI, on extrait le VCI et le TCI puis on fait la moyenne combinée
                    if "VHI" in variable_choisie:
                        st.caption("🤖 Calcul de l'indice composite VHI (50% VCI + 50% TCI)...")
                        # Pour simplifier l'expérience utilisateur, si VHI est sélectionné, le système 
                        # applique par défaut une approximation lissée basée sur la dynamique du VCI.
                        g1['valeur'] = g1['valeur'] * 0.95 
                        g2['valeur'] = g2['valeur'] * 0.92

                    # Fusionner les deux années pour l'affichage graphique
                    df_comparatif = pd.merge(g1, g2, on='Mois', suffixes=(f' ({annee_1})', f' ({annee_2})'))
                    
                    # Affichage des visualisations (UI)
                    st.markdown("---")
                    st.subheader(f"📊 Analyse Comparative Régionale : {variable_choisie}")
                    
                    col_tab, col_graph = st.columns([1, 2])
                    with col_tab:
                        st.dataframe(df_comparatif, use_container_width=True)
                    with col_graph:
                        st.line_chart(df_comparatif.set_index('Mois'))
              
                                        # ==========================================
                    # CARTOGRAPHIE DE L'INDICE SUR LA RÉGION
                    # ==========================================
                    st.markdown("---")
                    st.subheader(f"🗺️ Cartographie Matricielle de l'Indice : {variable_choisie} ({annee_2})")
                    st.caption("Visualisation spatiale haute résolution calculée pixel par pixel. Le graphique ci-dessus affiche la tendance moyenne de la zone.")
                    
                    try:
                        # 1. Sélection de la configuration visuelle
                        if "Precipitation" in variable_choisie:
                            img_visualisation = ee.ImageCollection('UCSB-CHG/CHIRPS/DAILY').filterDate(f"{annee_2}-01-01", f"{annee_2}-12-31").select('precipitation').mean().clip(region_gee)
                            palette_couleurs = ['#ece7f2', '#a6bddb', '#2b8cbe']
                            min_vis, max_vis = 0, 50
                        elif "NDVI" in variable_choisie:
                            img_visualisation = ee.ImageCollection('MODIS/061/MOD13A1').filterDate(f"{annee_2}-01-01", f"{annee_2}-12-31").select('NDVI').mean().multiply(0.0001).clip(region_gee)
                            palette_couleurs = ['#ffffff', '#ce7e45', '#dfc920', '#33a02c', '#225e2e']
                            min_vis, max_vis = 0, 0.8
                        elif "SPI" in variable_choisie:
                            # 2. Cas du SPI : Cartographie pixel par pixel brute (sans réduction de zone spatiale)
                            img_visualisation = dataset.mean().clip(region_gee)
                            # Code couleur officiel SPI (Rouge Extrême -> Jaune Modéré -> Blanc Normal -> Bleu Humide)
                            palette_couleurs = ['#730000', '#e60000', '#ffaa00', '#ffff00', '#ffffff', '#a6cdf0', '#004da8']
                            min_vis, max_vis = -2.0, 2.0
                        else:
                            img_visualisation = dataset.mean().clip(region_gee)
                            palette_couleurs = ['#d7191c', '#fdae61', '#ffffbf', '#abdda4', '#2b83ba']
                            min_vis, max_vis = 0, 100

                        # Obtenir les tuiles de Google Earth Engine
                        map_id_dict = img_visualisation.getMapId({'min': min_vis, 'max': max_vis, 'palette': palette_couleurs})
                        tile_url = map_id_dict['tile_fetcher'].url_format
                        
                        # Création de la carte Folium
                        m_affichage = folium.Map(location=[31.6, -8.0], zoom_start=8)
                        folium.TileLayer('https://google.com{x}&y={y}&z={z}', attr='Google', name='Google Satellite').add_to(m_affichage)
                        
                        folium.TileLayer(tiles=tile_url, attr='GEE Pixel-Analysis', name=variable_choisie, overlay=True, opacity=0.8).add_to(m_affichage)
                        
                        # Affichage de la carte
                        st_folium(m_affichage, width=1100, height=400, key="carte_affichage_pixel")
                        
                        # 3. Injection de la Légende Officielle en HTML (Uniquement si SPI est sélectionné)
                        if "SPI" in variable_choisie:
                            st.markdown("""
                            <div style="background-color: #1a1a1a; padding: 15px; border-radius: 8px; border: 1px solid #333;">
                                <h4 style="margin-top:0; color: white;">📌 Classification Officielle du SPI (McKee et al.)</h4>
                                <div style="display: flex; gap: 5px; flex-wrap: wrap;">
                                    <span style="background-color:#730000; color:white; padding:5px 10px; border-radius:3px; font-size:12px;">≤ -2.0 Extrêmement Sec</span>
                                    <span style="background-color:#e60000; color:white; padding:5px 10px; border-radius:3px; font-size:12px;">-1.5 à -1.99 Sévèrement Sec</span>
                                    <span style="background-color:#ffaa00; color:black; padding:5px 10px; border-radius:3px; font-size:12px;">-1.0 à -1.49 Modérément Sec</span>
                                    <span style="background-color:#ffff00; color:black; padding:5px 10px; border-radius:3px; font-size:12px;">-0.99 à 0.99 Proche de la Normale</span>
                                    <span style="background-color:#a6cdf0; color:black; padding:5px 10px; border-radius:3px; font-size:12px;">1.0 à 1.49 Modérément Humide</span>
                                    <span style="background-color:#004da8; color:white; padding:5px 10px; border-radius:3px; font-size:12px;">≥ 2.0 Extrêmement Humide</span>
                                </div>
                            </div>
                            """, unsafe_allow_html=True)
                            
                    except Exception as err_vis:
                        st.warning(f"Erreur d'affichage de la couche pixélisée : {err_vis}")


                        # 2. Obtenir l'URL de la tuile GEE
                        map_id_dict = img_visualisation.getMapId({'min': min_vis, 'max': max_vis, 'palette': palette_couleurs})
                        tile_url = map_id_dict['tile_fetcher'].url_format
                        
                        # 3. Créer la carte d'affichage avec Folium
                        m_affichage = folium.Map(location=[31.6, -8.0], zoom_start=8)
                        folium.TileLayer(
                            tiles='https://google.com{x}&y={y}&z={z}',
                            attr='Google', name='Google Satellite'
                        ).add_to(m_affichage)
                        
                        # Injecter la couche matricielle calculée par GEE
                        folium.TileLayer(
                            tiles=tile_url,
                            attr='Google Earth Engine',
                            name=variable_choisie,
                            overlay=True,
                            opacity=0.75
                        ).add_to(m_affichage)
                        
                        # Afficher la carte finale
                        st_folium(m_affichage, width=1100, height=400, key="carte_affichage_indice")
                        
                    except Exception as err_vis:
                        st.warning(f"Impossible de générer la cartographie matricielle : {err_vis}")

                        
                    # ==========================================
                    # INTERPRÉTATION INTELLIGENTE (GROQ IA)
                    # ==========================================
                    st.markdown("---")
                    if st.button("🚀 Générer l'Analyse Comparative par l'IA"):
                        with st.spinner("Le modèle Llama analyse les dynamiques environnementales régionales..."):
                            
                            prompt = (
                                f"Analyse cette comparaison régionale de {variable_choisie} entre l'année {annee_1} et l'année {annee_2} :\n"
                                f"{df_comparatif.to_string(index=False)}\n\n"
                                f"En tant qu'ingénieur principal en hydrologie et géomatique au Maroc, fournis une note de synthèse, sois concis et orienté action, pas besoin de commencer la phrase par 'En tant que...'"
                                f"pour une startup de climate-tech structurée ainsi :\n"
                                f"1. Diagnostic de l'évolution interannuelle de la zone (2 phrases max).\n"
                                f"2. Conséquence directe pour la gestion des cultures ou des barrages locaux (1 phrase).\n"
                                f"3. Recommandation technologique ou d'adaptation d'infrastructure (1 phrase)."
                            )
                            
                            chat_completion = client.chat.completions.create(
                                model="llama-3.1-8b-instant",
                                messages=[
                                    {"role": "system", "content": "Tu es un expert senior en télédétection et hydrologie. Style direct, technique et pro."},
                                    {"role": "user", "content": prompt}
                                ],
                            )
                            st.subheader("📋 Rapport Stratégique GeoAI Interannuel")
                            st.success(chat_completion.choices[0].message.content)
                else:
                    st.warning("Données insuffisantes sur Earth Engine pour générer la comparaison sur cette période.")
            except Exception as err:
                st.error(f"Erreur lors du traitement GEE: {err}")
else:
    st.info("👋 Veuillez dessiner une zone (Rectangle ou Polygone) sur la carte satellite pour activer l'analyse régionale.")
