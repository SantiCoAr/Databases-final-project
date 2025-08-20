#!/usr/bin/env python3
"""
load_data.py

Script para cargar datos en la infraestructura del proyecto.
- Reinicia la base de datos MySQL (si existe, se borra y se recrea)
- Reinicia la colección de MongoDB
- Lee los ficheros JSON de reviews (línea por línea) e inserta los datos en SQL y MongoDB.

Requisitos:
    - Un fichero de configuración llamado configuracion.py con las siguientes variables:
        MYSQL_HOST, MYSQL_PORT, MYSQL_USER, MYSQL_PASSWORD, MYSQL_DB
        MONGO_URI, MONGO_DB, MONGO_COLLECTION
        TOYS_FILE, VIDEO_GAMES_FILE, DIGITAL_MUSIC_FILE, MUSICAL_INSTRUMENTS_FILE

"""

import json
import datetime
import pymysql
from pymongo import MongoClient
import os

# Importar configuración (deben definirse en el fichero configuracion.py)
from configuracion import *

# Parámetro para determinar el tamaño de lote en el que vamos a hacer commit en MySQL y bulk insert en MongoDB
BATCH_SIZE = 50000

# Función para inicializar (borrar y crear) la base de datos MySQL
def init_mysql():
    # Conectar al servidor MySQL (sin especificar base de datos para poder borrarla/crear)
    conn = pymysql.connect(
        host=MYSQL_HOST,
        user=MYSQL_USER,
        password=MYSQL_PASSWORD,
        autocommit=False  # Desactivamos autocommit para controlar los commits en lote
    )
    cursor = conn.cursor()
    
    # Borrar la base de datos si existe
    cursor.execute(f"DROP DATABASE IF EXISTS {MYSQL_DB}")
    # Crear la base de datos
    cursor.execute(f"CREATE DATABASE {MYSQL_DB}")
    cursor.execute(f"USE {MYSQL_DB}")
    
    # Crear la tabla de Categorias
    cursor.execute("""
        CREATE TABLE Categorias (
            id_category INT AUTO_INCREMENT PRIMARY KEY,
            category_name VARCHAR(255) UNIQUE
        )
    """)
    
    # Crear la tabla de Usuarios
    cursor.execute("""
        CREATE TABLE Usuarios (
            user_id INT AUTO_INCREMENT PRIMARY KEY,
            reviewer_id VARCHAR(255) UNIQUE,
            reviewer_name VARCHAR(255)
        )
    """)
    
    # Crear la tabla de Productos, ahora incluyendo el asin
    cursor.execute("""
        CREATE TABLE Productos (
            product_id INT AUTO_INCREMENT PRIMARY KEY,
            asin VARCHAR(255) UNIQUE,
            id_category INT,
            FOREIGN KEY (id_category) REFERENCES Categorias(id_category)
        )
    """)
    
    # Crear la tabla de Reviews
    cursor.execute("""
        CREATE TABLE Reviews (
            review_id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT,
            product_id INT,
            overall INT,
            unixTime INT,
            date DATE,
            FOREIGN KEY (user_id) REFERENCES Usuarios(user_id),
            FOREIGN KEY (product_id) REFERENCES Productos(product_id)
        )
    """)
    
    print("Base de datos MySQL creada exitosamente.")
    return conn, cursor

# Función para inicializar MongoDB (borrar colección)
def init_mongodb():
    client = MongoClient(MONGO_URI)
    db = client[MONGO_DB]
    collection = db[MONGO_COLLECTION]
    # Borrar la colección si existe
    collection.drop()
    print("Colección MongoDB 'detalles_reviews' reiniciada.")
    return client, db, collection

def process_files(mysql_cursor, mysql_conn, mongo_collection):
    # Lista de ficheros con su categoría asociada
    files = [
        {"path": TOYS_FILE, "category": "Toys and Games"},
        {"path": VIDEO_GAMES_FILE, "category": "Video Games"},
        {"path": DIGITAL_MUSIC_FILE, "category": "Digital Music"},
        {"path": MUSICAL_INSTRUMENTS_FILE, "category": "Musical Instruments"}
    ]
    
    # Diccionarios para mapear ids originales a nuestros ids generados
    user_mapping = {}      # key: reviewerID original, value: user_id (SQL)
    product_mapping = {}   # key: asin original, value: product_id (SQL)
    category_mapping = {}  # key: category name, value: id_category (SQL)
    
    # Insertar las categorías (una sola vez)
    for file in files:
        cat_name = file["category"]
        if cat_name not in category_mapping:
            mysql_cursor.execute("INSERT INTO Categorias (category_name) VALUES (%s)", (cat_name,))
            mysql_conn.commit()  # Aquí el commit es puntual porque es poco frecuente
            cat_id = mysql_cursor.lastrowid
            category_mapping[cat_name] = cat_id
    
    # Contadores para el batch
    line_count = 0
    mongo_docs_batch = []  # Acumular documentos para MongoDB
    
    # Procesar cada fichero de reviews
    for file in files:
        file_path = file["path"]
        cat_name = file["category"]
        id_category = category_mapping[cat_name]
        
        if not os.path.exists(file_path):
            print(f"El fichero {file_path} no existe. Se saltará.")
            continue
        
        print(f"Procesando fichero: {file_path}")
        with open(file_path, 'r', encoding='utf-8') as f:
            for line in f:
                line_count += 1
                try:
                    review = json.loads(line)
                except json.JSONDecodeError as e:
                    print(f"Error al decodificar JSON en la línea {line_count}: {e}")
                    continue
                
                # Extraer datos relevantes
                orig_reviewer_id = review.get("reviewerID")
                reviewer_name = review.get("reviewerName")
                asin = review.get("asin")
                overall = review.get("overall")
                unixTime = review.get("unixReviewTime")
                reviewTime_str = review.get("reviewTime")
                summary = review.get("summary")
                review_text = review.get("reviewText")
                helpful = review.get("helpful")
                
                # Convertir reviewTime a objeto date
                try:
                    date_obj = datetime.datetime.strptime(reviewTime_str, "%m %d, %Y").date()
                except Exception as e:
                    print(f"Error al parsear fecha '{reviewTime_str}' en la línea {line_count}: {e}")
                    continue
                
                # Insertar usuario si no existe (usando mapping)
                if orig_reviewer_id not in user_mapping:
                    mysql_cursor.execute(
                        "INSERT INTO Usuarios (reviewer_id, reviewer_name) VALUES (%s, %s)",
                        (orig_reviewer_id, reviewer_name)
                    )
                    new_user_id = mysql_cursor.lastrowid
                    user_mapping[orig_reviewer_id] = new_user_id
                user_id = user_mapping[orig_reviewer_id]
                
                # Insertar producto si no existe (comprobando por asin)
                if asin not in product_mapping:
                    mysql_cursor.execute(
                        "INSERT INTO Productos (asin, id_category) VALUES (%s, %s)",
                        (asin, id_category)
                    )
                    new_product_id = mysql_cursor.lastrowid
                    product_mapping[asin] = new_product_id
                product_id = product_mapping[asin]
                
                # Insertar review en la tabla Reviews
                mysql_cursor.execute(
                    "INSERT INTO Reviews (user_id, product_id, overall, unixTime, date) VALUES (%s, %s, %s, %s, %s)",
                    (user_id, product_id, overall, unixTime, date_obj)
                )
                new_review_id = mysql_cursor.lastrowid
                
                # En lugar de hacer insert_one en cada review, acumulamos en una lista
                mongo_docs_batch.append({
                    "review_id": new_review_id,
                    "product_id": product_id,
                    "summary": summary,
                    "review_text": review_text,
                    "helpful": helpful
                })
                
                # Cada BATCH_SIZE líneas se hace commit y bulk insert en MongoDB
                if line_count % BATCH_SIZE == 0:
                    mysql_conn.commit()
                    if mongo_docs_batch:
                        mongo_collection.insert_many(mongo_docs_batch)
                        mongo_docs_batch = []  # Reiniciar el batch
                    print(f"{line_count} líneas procesadas y comprometidas.")
    
    # Commit final para las líneas restantes
    mysql_conn.commit()
    if mongo_docs_batch:
        mongo_collection.insert_many(mongo_docs_batch)
    
    print(f"Se procesaron un total de {line_count} líneas.")
    
def main():
    print("Iniciando carga de datos...")
    
    # Inicializar MySQL
    mysql_conn, mysql_cursor = init_mysql()
    
    # Inicializar MongoDB
    mongo_client, mongo_db, mongo_collection = init_mongodb()
    
    # Procesar ficheros y cargar datos (en lotes)
    process_files(mysql_cursor, mysql_conn, mongo_collection)
    
    # Cerrar conexiones
    mysql_conn.close()
    mongo_client.close()
    
    print("Carga de datos completada exitosamente.")

if __name__ == "__main__":
    main()
