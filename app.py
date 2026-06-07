import streamlit as st
import pandas as pd
from groq import Groq
import folium
from streamlit_folium import st_folium
from folium.plugins import Draw
import ee
import zipfile
import shapefile
import os
import tempfile

# 1. Initialize cloud connections (GEE and Groq)
try:
    ee.Initialize(project='aiengineeringlearning')
except Exception as e:
    st.error(f"Earth Engine connection error: {e}")

# Load Groq API key from environment or Streamlit secrets; do NOT hardcode keys.
groq_key = os.environ.get("GROQ_API_KEY")
try:
    # Streamlit secrets support (optional)
    if not groq_key and hasattr(st, "secrets"):
        groq_key = st.secrets.get("GROQ_API_KEY")
except Exception:
    pass

if groq_key:
    client = Groq(api_key=groq_key)
else:
    client = None
    st.warning("Groq API key not found — AI features disabled. Set GROQ_API_KEY in environment or Streamlit secrets.")

st.set_page_config(page_title="GeoAI Hydro Distributed", page_icon="🌍", layout="wide")
st.title("🌍 GeoAI Regional Analysis Platform")
st.caption("Select indicators and draw a polygon or upload a Shapefile for pixel-level analysis.")
# ==========================================
# USER INTERFACE (SIDEBAR)
# ==========================================
st.sidebar.header("⚙️ Analysis Settings")

selected_variable = st.sidebar.selectbox(
    "Select index / variable:",
    [
        "Precipitation (CHIRPS)", 
        "NDVI (MODIS Vegetation)", 
        "VCI (Vegetation Condition Index)", 
        "TCI (Thermal Condition Index)", 
        "VHI (Vegetation Health Index)",
        "SPI-3 (Standardized Precipitation Index - 3 Months)",
        "SPI-9 (Standardized Precipitation Index - 9 Months)"
    ]
)

month_names = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December"
]
# Map of standardized month numbers
month_index_map = {m: i+1 for i, m in enumerate(month_names)}

if "SPI" in selected_variable:
    st.sidebar.subheader("📅 Temporal Selection for SPI")
    map_year = st.sidebar.number_input("Select year:", min_value=1982, max_value=2026, value=2025)
    map_month_text = st.sidebar.selectbox("Select month:", month_names, index=4)  # May by default
    map_month_num = month_index_map[map_month_text]

    # For comparative annual chart
    year1 = st.sidebar.number_input("Comparison year (Chart):", min_value=1982, max_value=2026, value=2020)
    year2 = map_year
else:
    col_an1, col_an2 = st.sidebar.columns(2)
    with col_an1:
        year1 = st.sidebar.number_input("Year 1:", min_value=1982, max_value=2026, value=2020)
    with col_an2:
        year2 = st.sidebar.number_input("Year 2:", min_value=1982, max_value=2026, value=2025)

st.sidebar.markdown("---")
st.sidebar.header("📁 Region Upload (Optional)")
# upload widget
shapefile_zip = st.sidebar.file_uploader("Upload your region (.zip containing .shp, .shx, .dbf)", type=["zip"])
# ==========================================
# Secure handling of uploaded Shapefile
# ==========================================
uploaded_region = None
if shapefile_zip is not None:
    try:
        # Use a system-managed temporary directory for safe extraction
        with tempfile.TemporaryDirectory() as temp_dir:
            zip_path = os.path.join(temp_dir, "upload.zip")
            with open(zip_path, "wb") as f:
                f.write(shapefile_zip.getbuffer())

            with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                zip_ref.extractall(temp_dir)

            shp_path = None
            for root, dirs, files in os.walk(temp_dir):
                for filename in files:
                    if filename.endswith('.shp'):
                        shp_path = os.path.join(root, filename)
                        break

            if shp_path is not None:
                sf = shapefile.Reader(shp_path)
                shapes = sf.shapes()
                if shapes:
                    shp_coords = shapes[0].points  # take first polygon coordinates
                    gee_coords = [[lon, lat] for lon, lat in shp_coords]
                    # Ensure polygon closure by repeating the first point if needed
                    if gee_coords[0] != gee_coords[-1]:
                        gee_coords.append(gee_coords[0])
                    uploaded_region = ee.Geometry.Polygon([gee_coords])
                    st.sidebar.success("✅ Shapefile loaded successfully!")
                sf.close()
            else:
                st.sidebar.error("No .shp file found in the archive.")
    except Exception as e:
        st.sidebar.error(f"Error reading Shapefile: {e}")

# ==========================================
# INTERACTIVE SELECTION MAP
# ==========================================
st.header("🗺️ Study Area and Spatial Selection")
m = folium.Map(location=[31.6, -8.0], zoom_start=7)
folium.TileLayer(
    tiles='https://google.com{x}&y={y}&z={z}',
    attr='Google', name='Google Satellite', overlay=False, control=True
).add_to(m)

Draw(export=False, position='topleft', 
     draw_options={'polyline': False, 'circle': False, 'marker': False, 'circlemarker': False}).add_to(m)

map_draw_data = st_folium(m, width=1100, height=350, key="regional_map")

region_geom = None
region_active = False

if uploaded_region is not None:
    region_geom = uploaded_region
    region_active = True
    st.info("ℹ️ Analysis based on the imported Shapefile.")
elif map_draw_data and map_draw_data.get("last_active_drawing"):
    drawing = map_draw_data["last_active_drawing"]
    geom_type = drawing["geometry"]["type"]
    raw_coords = drawing["geometry"]["coordinates"]
    if geom_type == "Polygon":
        region_geom = ee.Geometry.Polygon(raw_coords)
        region_active = True
# ==========================================
# GEE LOGIC & DATA ARCHITECTURE (CORRECTED)
# ==========================================
if region_active and region_geom is not None:
    st.success("📐 Active region detected! Computing distributed matrix...")

    def extract_region_data(year, variable):
        start_date = f"{year}-01-01"
        end_date = f"{year}-12-31"
        ref_start = "1982-01-01"
        ref_end = "2025-12-31"

        # Use explicit branching to avoid mixing SPI logic
        if variable == "Precipitation (CHIRPS)":
            collection = ee.ImageCollection('UCSB-CHG/CHIRPS/DAILY').select('precipitation')
            data_band = 'precipitation'

            month_list = ee.List.sequence(1, 12)
            def collect_monthly(m):
                start_m = ee.Date.fromYMD(year, m, 1)
                end_m = start_m.advance(1, 'month')
                monthly = collection.filterDate(start_m, end_m).sum().rename('precipitation')
                return monthly.set('system:time_start', start_m.millis())

            dataset = ee.ImageCollection.fromImages(month_list.map(collect_monthly))

            def reduce_image(image):
                stats = image.reduceRegion(reducer=ee.Reducer.mean(), geometry=region_geom, scale=5000)
                date_ms = image.get('system:time_start')
                return ee.Feature(None, {'timestamp': date_ms, 'value': stats.get(data_band)})
            features = dataset.map(reduce_image).filter(ee.Filter.notNull(['value'])).getInfo()['features']
            return [f['properties'] for f in features], dataset
        
        elif variable == "NDVI (MODIS Vegetation)":
            collection = ee.ImageCollection('MODIS/061/MOD13A1').select('NDVI')
            data_band = 'NDVI'
            dataset = collection.filterDate(start_date, end_date)

            def reduce_image(image):
                stats = image.reduceRegion(reducer=ee.Reducer.mean(), geometry=region_geom, scale=5000)
                value = ee.Number(stats.get(data_band)).multiply(0.0001)
                date_ms = image.get('system:time_start')
                return ee.Feature(None, {'timestamp': date_ms, 'value': value})
            features = dataset.map(reduce_image).filter(ee.Filter.notNull(['value'])).getInfo()['features']
            return [f['properties'] for f in features], dataset
            
        elif variable == "VCI (Vegetation Condition Index)":
            # VCI: (NDVI - NDVI_min) / (NDVI_max - NDVI_min) * 100
            modis_ndvi = ee.ImageCollection('MODIS/061/MOD13A1').select('NDVI')
            ndvi_hist = modis_ndvi.filterDate(ref_start, ref_end)
            ndvi_min = ndvi_hist.reduce(ee.Reducer.min())
            ndvi_max = ndvi_hist.reduce(ee.Reducer.max())

            target_collection = modis_ndvi.filterDate(start_date, end_date)
            def compute_vci_image(img):
                vci = img.expression('((NDVI - min) / (max - min)) * 100', {
                    'NDVI': img.select('NDVI'), 'min': ndvi_min, 'max': ndvi_max
                }).rename('VCI')
                return img.addBands(vci).copyProperties(img, ['system:time_start'])

            dataset = target_collection.map(compute_vci_image).select('VCI')
            data_band = 'VCI'
            def reduce_image(image):
                stats = image.reduceRegion(reducer=ee.Reducer.mean(), geometry=region_geom, scale=5000)
                value = stats.get(data_band)
                date_ms = image.get('system:time_start')
                return ee.Feature(None, {'timestamp': date_ms, 'value': value})

            features = dataset.map(reduce_image).filter(ee.Filter.notNull(['value'])).getInfo()['features']
            return [f['properties'] for f in features], dataset

        elif variable == "TCI (Thermal Condition Index)":
            # TCI: (LST_max - LST) / (LST_max - LST_min) * 100
            modis_lst = ee.ImageCollection('MODIS/061/MOD11A1').select('LST_Day_1km')
            lst_hist = modis_lst.filterDate(ref_start, ref_end)
            lst_min = lst_hist.reduce(ee.Reducer.min())
            lst_max = lst_hist.reduce(ee.Reducer.max())

            target_collection = modis_lst.filterDate(start_date, end_date)
            def compute_tci_image(img):
                tci = img.expression('((max - LST) / (max - min)) * 100', {
                    'LST': img.select('LST_Day_1km'), 'min': lst_min, 'max': lst_max
                }).rename('TCI')
                return img.addBands(tci).copyProperties(img, ['system:time_start'])

            dataset = target_collection.map(compute_tci_image).select('TCI')
            data_band = 'TCI'
            def reduce_image(image):
                stats = image.reduceRegion(reducer=ee.Reducer.mean(), geometry=region_geom, scale=5000)
                value = stats.get(data_band)
                date_ms = image.get('system:time_start')
                return ee.Feature(None, {'timestamp': date_ms, 'value': value})

            features = dataset.map(reduce_image).filter(ee.Filter.notNull(['value'])).getInfo()['features']
            return [f['properties'] for f in features], dataset

        elif variable == "VHI (Vegetation Health Index)":
            # VHI: combination 50% VCI + 50% TCI
            modis_ndvi = ee.ImageCollection('MODIS/061/MOD13A1').select('NDVI')
            modis_lst = ee.ImageCollection('MODIS/061/MOD11A1').select('LST_Day_1km')

            ndvi_hist = modis_ndvi.filterDate(ref_start, ref_end)
            lst_hist = modis_lst.filterDate(ref_start, ref_end)
            ndvi_min = ndvi_hist.reduce(ee.Reducer.min())
            ndvi_max = ndvi_hist.reduce(ee.Reducer.max())
            lst_min = lst_hist.reduce(ee.Reducer.min())
            lst_max = lst_hist.reduce(ee.Reducer.max())

            ndvi_target = modis_ndvi.filterDate(start_date, end_date)
            lst_target = modis_lst.filterDate(start_date, end_date)

            # Synchronize NDVI and LST by date to compose VHI
            time_filter = ee.Filter.equals(leftField='system:time_start', rightField='system:time_start')
            joiner = ee.Join.inner()
            pairs = joiner.apply(ndvi_target, lst_target, time_filter)

            def compute_vhi_from_pair(f):
                ndvi_img = ee.Image(ee.Feature(f).get('primary'))
                lst_img = ee.Image(ee.Feature(f).get('secondary'))
                vci = ndvi_img.expression('((NDVI - min) / (max - min)) * 100', {
                    'NDVI': ndvi_img.select('NDVI'), 'min': ndvi_min, 'max': ndvi_max
                })
                tci = lst_img.expression('((max - LST) / (max - min)) * 100', {
                    'LST': lst_img.select('LST_Day_1km'), 'min': lst_min, 'max': lst_max
                })
                vhi = vci.multiply(0.5).add(tci.multiply(0.5)).rename('VHI')
                return vhi.copyProperties(ndvi_img, ['system:time_start'])

            dataset = ee.ImageCollection(pairs.map(compute_vhi_from_pair)).select('VHI')
            data_band = 'VHI'
            def reduce_image(image):
                stats = image.reduceRegion(reducer=ee.Reducer.mean(), geometry=region_geom, scale=5000)
                value = stats.get(data_band)
                date_ms = image.get('system:time_start')
                return ee.Feature(None, {'timestamp': date_ms, 'value': value})

            features = dataset.map(reduce_image).filter(ee.Filter.notNull(['value'])).getInfo()['features']
            return [f['properties'] for f in features], dataset

        elif "SPI" in variable:
            # Strict monthly statistical interpolation for SPI
            accumulation_days = 90 if "SPI-3" in variable else 270
            chirps_all = ee.ImageCollection('UCSB-CHG/CHIRPS/DAILY').select('precipitation')

            month_seq = ee.List.sequence(1, 12)
            years_seq = ee.List.sequence(1982, 2025)

            def generate_monthly_history(a):
                def cumulate_by_month(m):
                    # For each year a and month m compute the accumulation over the same window as the target
                    ref_end = ee.Date.fromYMD(a, m, 1).advance(1, 'month')
                    ref_start = ref_end.advance(-accumulation_days, 'day')
                    cumul_ref = chirps_all.filterDate(ref_start, ref_end).sum().rename('cumulative')
                    return cumul_ref.set('month', m).set('year', a)
                return month_seq.map(cumulate_by_month)

            raw_ref_images = ee.ImageCollection(years_seq.map(generate_monthly_history).flatten())

            target_month_list = ee.List.sequence(1, 12)
            def build_monthly_target(m):
                target_end = ee.Date.fromYMD(year, m, 1).advance(1, 'month')
                target_start = target_end.advance(-accumulation_days, 'day')
                cumul_target = chirps_all.filterDate(target_start, target_end).sum().rename('cumulative')
                return cumul_target.set('system:time_start', ee.Date.fromYMD(year, m, 1).millis()).set('month', m)

            collection_target = ee.ImageCollection.fromImages(target_month_list.map(build_monthly_target))

            def standardize_by_month(m):
                month_cums = raw_ref_images.filter(ee.Filter.eq('month', m)).map(lambda img: img.rename('cumulative'))
                mean_m = month_cums.reduce(ee.Reducer.mean())
                std_m = month_cums.reduce(ee.Reducer.stdDev())

                img_target_m = collection_target.filter(ee.Filter.eq('month', m)).first()
                # Numerical safety: add a small epsilon to avoid divide-by-zero
                spi_m = img_target_m.expression('(cumulative - mean) / (std + 0.1)', {
                    'cumulative': img_target_m.select('cumulative'), 'mean': mean_m, 'std': std_m
                }).rename('SPI_PIXEL')
                return spi_m.copyProperties(img_target_m, ['system:time_start']).set('month_prop', m)

            dataset = ee.ImageCollection.fromImages(target_month_list.map(standardize_by_month))
            data_band = 'SPI_PIXEL'

            def reduce_spi_basin(image):
                stats = image.reduceRegion(reducer=ee.Reducer.mean(), geometry=region_geom, scale=5000)
                spi_val = stats.get('SPI_PIXEL')
                clipped = ee.Number(spi_val).clamp(-3.0, 3.0)
                date_ms = image.get('system:time_start')
                return ee.Feature(None, {'timestamp': date_ms, 'value': clipped})

            features = dataset.map(reduce_spi_basin).filter(ee.Filter.notNull(['value'])).getInfo()['features']
            return [f['properties'] for f in features], dataset
    with st.spinner(f"Cloud processing in progress for {selected_variable}..."):
        try:
            props_1, dataset_1 = extract_region_data(year1, selected_variable)
            props_2, dataset_2 = extract_region_data(year2, selected_variable)
            
            if props_1 and props_2:
                df1 = pd.DataFrame(props_1)
                df1['date'] = pd.to_datetime(df1['timestamp'], unit='ms')
                df1['Month'] = df1['date'].dt.strftime('%B')

                df2 = pd.DataFrame(props_2)
                df2['date'] = pd.to_datetime(df2['timestamp'], unit='ms')
                df2['Month'] = df2['date'].dt.strftime('%B')
                
                month_order = [
                    'January', 'February', 'March', 'April', 'May', 'June', 
                    'July', 'August', 'September', 'October', 'November', 'December'
                ]
                df1['Month'] = pd.Categorical(df1['Month'], categories=month_order, ordered=True)
                df2['Month'] = pd.Categorical(df2['Month'], categories=month_order, ordered=True)

                if selected_variable == "Precipitation (CHIRPS)":
                    g1 = df1.groupby('Month', observed=False)['value'].sum().reset_index()
                    g2 = df2.groupby('Month', observed=False)['value'].sum().reset_index()
                else:
                    g1 = df1.groupby('Month', observed=False)['value'].mean().reset_index()
                    g2 = df2.groupby('Month', observed=False)['value'].mean().reset_index()

                df_comparison = pd.merge(g1, g2, on='Month', suffixes=(f' ({year1})', f' ({year2})'))
                
                st.markdown("---")
                st.subheader(f"📊 Average Monthly Evolution over the Area: {selected_variable}")
                col_tab, col_graph = st.columns(2)
                with col_tab:
                    st.dataframe(df_comparison, use_container_width=True)
                with col_graph:
                    st.line_chart(df_comparison.set_index('Month'))
                
                # ==========================================
                # FINAL PIXEL-BY-PIXEL MAPPING
                # ==========================================
                st.markdown("---")
                if "SPI" in selected_variable:
                    st.subheader(f"🗺️ Distributed Matrix of {selected_variable}: for {map_month_text} {map_year}")
                    # extract the image by its index position (0..11) in the GEE image list
                    gee_image_list = dataset_2.toList(12)
                    img_visualization = ee.Image(gee_image_list.get(map_month_num - 1)).clip(region_geom)
                else:
                    st.subheader(f"🗺️ Annual Mean Spatial Rendering of the Index: {selected_variable} ({year2})")
                    if selected_variable == "Precipitation (CHIRPS)":
                        img_visualization = ee.ImageCollection('UCSB-CHG/CHIRPS/DAILY').filterDate(f"{year2}-01-01", f"{year2}-12-31").select('precipitation').mean().clip(region_geom)
                    elif selected_variable == "NDVI (MODIS Vegetation)":
                        img_visualization = ee.ImageCollection('MODIS/061/MOD13A1').filterDate(f"{year2}-01-01", f"{year2}-12-31").select('NDVI').mean().multiply(0.0001).clip(region_geom)
                    else:
                        img_visualization = dataset_2.mean().clip(region_geom)

                # color palette configuration
                if "Precipitation" in selected_variable:
                    color_palette = ['#ece7f2', '#a6bddb', '#2b8cbe']
                    min_vis, max_vis = 0, 50
                elif "NDVI" in selected_variable:
                    color_palette = ['#ffffff', '#ce7e45', '#dfc920', '#33a02c', '#225e2e']
                    min_vis, max_vis = 0, 0.8
                elif "SPI" in selected_variable:
                    color_palette = ['#730000', '#e60000', '#ffaa00', '#ffff00', '#a6cdf0', '#004da8']
                    min_vis, max_vis = -2.0, 2.0
                else:
                    color_palette = ['#d7191c', '#fdae61', '#ffffbf', '#abdda4', '#2b83ba']
                    min_vis, max_vis = 0, 100

                # Recenter Folium map [Lat, Lng]
                # Safely extract centroid coordinates
                raw_center = region_geom.centroid().getInfo()['coordinates']

                # If GEE returns nested list like [[lon, lat]] extract sublist
                if isinstance(raw_center[0], list):
                    lon_c = float(raw_center[0][0])
                    lat_c = float(raw_center[0][1])
                else:
                    lon_c = float(raw_center[0])
                    lat_c = float(raw_center[1])

                # Configure display Folium map with float coordinates
                display_map = folium.Map(location=[lat_c, lon_c], zoom_start=9)

                folium.TileLayer('https://google.com{x}&y={y}&z={z}', attr='Google', name='Google Satellite').add_to(display_map)
                
                try:
                    # Obtain image stats before generating tiles
                    try:
                        img_bands = img_visualization.bandNames().getInfo()
                    except Exception:
                        img_bands = None
                    try:
                        img_stats = img_visualization.reduceRegion(
                            reducer=ee.Reducer.minMax().combine(ee.Reducer.mean(), None, True),
                            geometry=region_geom, scale=5000
                        ).getInfo()
                    except Exception:
                        img_stats = None
                    

                    if not img_stats or all(v is None for v in img_stats.values()):
                        st.warning("The SPI image appears empty or fully masked for the selected region. Check the period and reference.")

                    # GEE expects palette as a CSV string; convert if needed
                    try:
                        palette_param = ','.join(color_palette) if isinstance(color_palette, (list, tuple)) else color_palette
                    except Exception:
                        palette_param = color_palette

                    # Determine the band name to visualize depending on selected index
                    if "SPI" in selected_variable:
                        band_name = 'SPI_PIXEL'
                    elif selected_variable == "Precipitation (CHIRPS)":
                        band_name = 'precipitation'
                    elif selected_variable == "NDVI (MODIS Vegetation)":
                        band_name = 'NDVI'
                    elif selected_variable == "VCI (Vegetation Condition Index)":
                        band_name = 'VCI'
                    elif selected_variable == "TCI (Thermal Condition Index)":
                        band_name = 'TCI'
                    elif selected_variable == "VHI (Vegetation Health Index)":
                        band_name = 'VHI'
                    else:
                        band_name = None

                    # If the SPI_PIXEL band is present in the image, force SPI palette and bounds
                    if img_bands and isinstance(img_bands, list) and 'SPI_PIXEL' in img_bands:
                        spi_palette = ['#730000', '#e60000', '#ffaa00', '#ffff00', '#a6cdf0', '#004da8']
                        palette_param = ','.join(spi_palette)
                        min_vis_local, max_vis_local = -2.0, 2.0
                        band_name = 'SPI_PIXEL'
                    else:
                        min_vis_local, max_vis_local = float(min_vis), float(max_vis)

                    vis_params = {'min': float(min_vis_local), 'max': float(max_vis_local), 'palette': palette_param}
                    if band_name:
                        vis_params['bands'] = band_name
                    

                    # Compute fraction of valid (unmasked) pixels in the region for this image
                    try:
                        mask_stats = img_visualization.mask().reduceRegion(
                            reducer=ee.Reducer.mean(), geometry=region_geom, scale=5000
                        ).getInfo()
                    except Exception:
                        mask_stats = None

                    percent_valid = None
                    try:
                        if mask_stats and isinstance(mask_stats, dict):
                            # the key name corresponds to the band name
                            key = band_name if band_name in mask_stats else list(mask_stats.keys())[0]
                            if mask_stats.get(key) is not None:
                                percent_valid = float(mask_stats.get(key)) * 100.0
                    except Exception:
                        percent_valid = None

                    # Compact summary for the user
                    try:
                        if img_stats:
                            min_val = img_stats.get(f"{band_name}_min") if band_name else None
                            max_val = img_stats.get(f"{band_name}_max") if band_name else None
                            mean_val = img_stats.get(f"{band_name}_mean") if band_name else None
                        else:
                            min_val = max_val = mean_val = None
                    except Exception:
                        min_val = max_val = mean_val = None

                    st.markdown("**SPI — Quick summary for the area**")
                    cols = st.columns(4)
                    cols[0].metric("Min SPI", round(min_val, 3) if min_val is not None else "N/A")
                    cols[1].metric("Mean SPI", round(mean_val, 3) if mean_val is not None else "N/A")
                    cols[2].metric("Max SPI", round(max_val, 3) if max_val is not None else "N/A")
                    cols[3].metric("% Valid pixels", f"{percent_valid:.1f}%" if percent_valid is not None else "N/A")

                    map_id_dict = img_visualization.getMapId(vis_params)
                    tile_url = map_id_dict['tile_fetcher'].url_format
                    folium.raster_layers.TileLayer(
                        tiles=tile_url, attr='GEE Distributed', name=selected_variable, overlay=True, opacity=0.9
                    ).add_to(display_map)
                except Exception as e_tile:
                    st.warning("No raster data available for this month/year.")

                st_folium(display_map, width=1100, height=420, key=f"display_map_final_{selected_variable}_{map_month_num if 'SPI' in selected_variable else 'annual'}")

                if "SPI" in selected_variable:
                    st.markdown("""
                    <div style="background-color: #1a1a1a; padding: 15px; border-radius: 8px; border: 1px solid #333;">
                        <h4 style="margin-top:0; color: white;">📌 SPI Legend (McKee et al.)</h4>
                        <div style="display: flex; gap: 6px; flex-wrap: wrap; align-items: center;">
                            <span style="background-color:#730000; color:white; padding:6px 12px; border-radius:4px; font-size:12px;">≤ -2.0 Extremely Dry</span>
                            <span style="background-color:#e60000; color:white; padding:6px 12px; border-radius:4px; font-size:12px;">-1.99 to -1.5 Severely Dry</span>
                            <span style="background-color:#ffaa00; color:black; padding:6px 12px; border-radius:4px; font-size:12px;">-1.49 to -1.0 Moderately Dry</span>
                            <span style="background-color:#ffff00; color:black; padding:6px 12px; border-radius:4px; font-size:12px;">-0.99 to 0.99 Near Normal</span>
                            <span style="background-color:#a6cdf0; color:black; padding:6px 12px; border-radius:4px; font-size:12px;">1.0 to 1.49 Moderately Wet</span>
                            <span style="background-color:#004da8; color:white; padding:6px 12px; border-radius:4px; font-size:12px;">≥ 2.0 Extremely Wet</span>
                        </div>
                    </div>
                    """, unsafe_allow_html=True)

                # AI interpretation
                st.markdown("---")
                if st.button("🚀 Generate AI Spatial Climate Analysis"):
                    if client is None:
                        st.error("Groq API key not configured. AI features are disabled.")
                    else:
                        with st.spinner("The model is analyzing environmental dynamics..."):
                            prompt = (
                                f"Analyze these trend data for {selected_variable}:\n"
                                f"{df_comparison.to_string(index=False)}\n\n"
                                f"As a senior hydrology engineer in Morocco, provide a concise brief: "
                                f"1. Diagnosis of the interannual trend for the area (max 2 sentences). "
                                f"2. Note on spatial heterogeneity of observed water stress (1 sentence). "
                                f"3. Infrastructure or local irrigation adaptation recommendation (1 sentence)."
                            )
                            chat_completion = None
                            try:
                                chat_completion = client.chat.completions.create(
                                    model="llama-3.1-8b-instant",
                                    messages=[
                                        {"role": "system", "content": "You are a senior expert in Moroccan hydrology and remote sensing. Style: concise, technical."},
                                        {"role": "user", "content": prompt}
                                    ],
                                )
                            except Exception as e:
                                st.error(f"Error calling Groq API: {e}")

                            st.subheader("📋 GeoAI Strategic Report")
                            message_content = ""
                            if chat_completion and getattr(chat_completion, "choices", None):
                                first_choice = chat_completion.choices[0]
                                if getattr(first_choice, "message", None):
                                    message_content = first_choice.message.content or ""
                            st.success(message_content or "No response was returned by the model.")
                # end AI button
            else:
                st.warning("Insufficient data found for this configuration.")
        except Exception as err:
            st.error(f"Error during GEE processing: {err}")
else:
    st.info("👋 Please draw a polygon on the map or upload a Shapefile (.zip) to begin.")
