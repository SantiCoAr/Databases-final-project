"""
inserta_dataset.py
 
Script para insertar un dataset adicional en la infraestructura del proyecto.
El fichero de dataset (con reviews) tiene la misma estructura que los demás.
La categoría se extrae del nombre del fichero (se elimina la extensión ".json").
Se insertan las reviews en la base de datos MySQL y los detalles en la colección
de MongoDB, sin afectar a los datos ya existentes.
 
Requisitos:
    - Un fichero de configuración llamado configuracion.py que defina:
        MYSQL_HOST, MYSQL_PORT, MYSQL_USER, MYSQL_PASSWORD, MYSQL_DB
        MONGO_URI, MONGO_DB, MONGO_COLLECTION
    - El fichero de dataset a insertar se pasa como argumento al script.
"""

import json
import datetime
import pymysql
from pymongo import MongoClient
import os
from configuracion import *

# IMPORTANTE: CAMBIAR NOMBRE DEL FICHERO A CARGAR EN LA BASE DE DATOS
filepath = "Pet_Supplies_5.json"

def get_mysql_connection():
    conn = pymysql.connect(
        host=MYSQL_HOST,
        user=MYSQL_USER,
        password=MYSQL_PASSWORD,
        database=MYSQL_DB,
    )
    return conn

def get_mongo_collection():
    client = MongoClient(MONGO_URI)
    db = client[MONGO_DB]
    collection = db[MONGO_COLLECTION]
    return client, db, collection

def obtener_categoria_del_nombre(filepath):
    """
    A partir del nombre del fichero se extrae la categoría.
    Por ejemplo, "Electronics.json" -> "Electronics"
    """
    base = os.path.basename(filepath)
    name, ext = os.path.splitext(base)
    return name

def cargar_mapping_usuarios(mysql_cursor):
    """Carga el mapping existente de usuarios (reviewerID -> user_id)."""
    mapping = {}
    mysql_cursor.execute("SELECT reviewer_id, user_id FROM Usuarios")
    for row in mysql_cursor.fetchall():
        mapping[row[0]] = row[1]
    return mapping

def cargar_mapping_productos(mysql_cursor):
    """Carga el mapping existente de productos (asin -> product_id)."""
    mapping = {}
    mysql_cursor.execute("SELECT asin, product_id FROM Productos")
    for row in mysql_cursor.fetchall():
        mapping[row[0]] = row[1]
    return mapping

def insertar_dataset(filepath):
    """
    Lee el fichero JSON línea por línea e inserta cada review:
      - Se extrae la categoría a partir del nombre del fichero.
      - Se inserta en la tabla Categorias si no existe, y se obtiene el id_category.
      - Se inserta el usuario en Usuarios si no existe (vía reviewerID).
      - Se inserta el producto en Productos si no existe (vía asin) asignándole la categoría.
      - Se inserta la review en Reviews.
      - Se inserta el detalle en MongoDB.
    Se utiliza un mecanismo de mapping en memoria para evitar consultas repetidas.
    Se hace commit único al final del procesamiento.
    """
    category_name = obtener_categoria_del_nombre(filepath)
    print(f"Categoría extraída del fichero: {category_name}")
    
    # Conexiones
    mysql_conn = get_mysql_connection()
    mysql_cursor = mysql_conn.cursor()
    mongo_client, mongo_db, mongo_collection = get_mongo_collection()
    
    try:
        # Cargamos usuarios y productos existentes 
        user_mapping = cargar_mapping_usuarios(mysql_cursor)
        product_mapping = cargar_mapping_productos(mysql_cursor)
        
        # Insertamos la categoría si no existe
        mysql_cursor.execute("SELECT id_category FROM Categorias WHERE category_name = %s", (category_name,))
        row = mysql_cursor.fetchone()
        if row:
            id_category = row[0]
            print(f"La categoría '{category_name}' ya existe con id {id_category}.")
        else:
            mysql_cursor.execute("INSERT INTO Categorias (category_name) VALUES (%s)", (category_name,))
            id_category = mysql_cursor.lastrowid
            print(f"Inserción de categoría '{category_name}' con id {id_category}.")
        
        # Procesamos el fichero línea por línea
        if not os.path.exists(filepath):
            print(f"El fichero {filepath} no existe.")
            return
        
        line_num = 0
        with open(filepath, 'r', encoding='utf-8') as f:
            for line in f:
                line_num += 1
                try:
                    review = json.loads(line)
                except json.JSONDecodeError as e:
                    print(f"Error de JSON en la línea {line_num}: {e}")
                    continue
                
                # Extraemos campos relevantes
                orig_reviewer_id = review.get("reviewerID")
                reviewer_name = review.get("reviewerName")
                asin = review.get("asin")
                overall = review.get("overall")
                unixTime = review.get("unixReviewTime")
                reviewTime_str = review.get("reviewTime")
                summary = review.get("summary")
                review_text = review.get("reviewText")
                helpful = review.get("helpful")
                
                # Modificamos el formato de la fecha
                try:
                    date_obj = datetime.datetime.strptime(reviewTime_str, "%m %d, %Y").date()
                except Exception as e:
                    print(f"Error al parsear la fecha '{reviewTime_str}' en la línea {line_num}: {e}")
                    continue
                
                # Insertamoa usuario si no existe 
                if orig_reviewer_id not in user_mapping:
                    mysql_cursor.execute("INSERT INTO Usuarios (reviewer_id, reviewer_name) VALUES (%s, %s)",
                                           (orig_reviewer_id, reviewer_name))
                    new_user_id = mysql_cursor.lastrowid
                    user_mapping[orig_reviewer_id] = new_user_id
                user_id = user_mapping[orig_reviewer_id]
                
                # Insertamos producto si no existe
                if asin not in product_mapping:
                    mysql_cursor.execute("INSERT INTO Productos (asin, id_category) VALUES (%s, %s)", (asin, id_category))
                    new_product_id = mysql_cursor.lastrowid
                    product_mapping[asin] = new_product_id
                product_id = product_mapping[asin]
                
                # Insertar la review en la tabla Reviews
                mysql_cursor.execute(
                    "INSERT INTO Reviews (user_id, product_id, overall, unixTime, date) VALUES (%s, %s, %s, %s, %s)",
                    (user_id, product_id, overall, unixTime, date_obj)
                )
                new_review_id = mysql_cursor.lastrowid
                
                # Insertar en MongoDB el detalle de la review
                mongo_collection.insert_one({
                    "review_id": new_review_id,
                    "product_id": product_id,
                    "summary": summary,
                    "review_text": review_text,
                    "helpful": helpful
                })
                
                if line_num % 1000 == 0:
                    print(f"{line_num} líneas procesadas...")
        
        # Hacemos commit final
        mysql_conn.commit()
        print(f"El fichero {filepath} se ha procesado correctamente.")
    
    except Exception as e:
        print("Ocurrió un error durante la inserción. Se ejecuta rollback.")
        mysql_conn.rollback()
        print(e)
    
    finally:
        mysql_conn.close()
        mongo_client.close()
        print("Inserción del dataset completada exitosamente.")



if __name__ == "__main__":
    insertar_dataset(filepath)
