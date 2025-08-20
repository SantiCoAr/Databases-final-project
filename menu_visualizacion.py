"""
menu_visualizacion.py

Script de visualización interactiva de los datos del proyecto.
Implementa las siguientes funcionalidades:
  1. Evolución de reviews por años (filtrable por categoría o "todo").
  2. Evolución de la popularidad de los artículos (por categoría o "todo").
  3. Histograma por nota (valor de 'overall').
  4. Evolución acumulada de las reviews a lo largo del tiempo para todas las categorías.
  5. Histograma de reviews por usuario.
  6. Nube de palabras basada en el campo 'summary' para una categoría (excluye palabras de 3 o menos letras).
  7. Gráfica adicional: Distribución de la longitud de los summaries.

El menú se muestra de forma interactiva y se repite hasta que el usuario decida salir.
"""

import pymysql
from pymongo import MongoClient
import matplotlib.pyplot as plt
from wordcloud import WordCloud
import datetime
import numpy as np
from collections import Counter
# Importar parámetros de configuración
import configuracion

# ----------------------- CONEXIONES -----------------------
def get_sql_connection():
    """Obtiene una conexión a la base de datos MySQL."""
    conn = pymysql.connect(
        host=configuracion.MYSQL_HOST,
        user=configuracion.MYSQL_USER,
        password=configuracion.MYSQL_PASSWORD,
        database=configuracion.MYSQL_DB,
        autocommit=True
    )
    return conn

def get_mongo_collection():
    """Obtiene la colección de MongoDB 'detalles_reviews'."""
    client = MongoClient(configuracion.MONGO_URI)
    db = client[configuracion.MONGO_DB]
    collection = db[configuracion.MONGO_COLLECTION]
    return client, collection

# ----------------------- FUNCIONALIDAD 1 -----------------------
def mostrar_evolucion_reviews_por_anio():
    """Muestra un histograma de la evolución de reviews por año, filtrable por categoría."""
    categoria = input("Ingrese el tipo de review (ej. 'Video Games', 'Toys and Games', 'Digital Music', 'Musical Instruments') o 'todo': ").strip()

    conn = get_sql_connection()
    cursor = conn.cursor()
    
    if categoria.lower() == "todo":
        query = "SELECT YEAR(date) AS anio, COUNT(*) AS cantidad FROM Reviews GROUP BY anio ORDER BY anio"
        cursor.execute(query)
    else:
        query = """
            SELECT YEAR(r.date) AS anio, COUNT(*) AS cantidad 
            FROM Reviews r
            JOIN Productos p ON r.product_id = p.product_id
            JOIN Categorias c ON p.id_category = c.id_category
            WHERE c.category_name = %s
            GROUP BY anio
            ORDER BY anio
        """
        cursor.execute(query, (categoria,))
    
    resultados = cursor.fetchall()
    conn.close()
    
    if not resultados:
        print("No se encontraron datos para la categoría especificada.")
        return

    anios = [row[0] for row in resultados]
    cantidades = [row[1] for row in resultados]

    plt.figure()
    plt.bar(anios, cantidades, color='skyblue')
    plt.xlabel("Año")
    plt.ylabel("Número de reviews")
    plt.title("Evolución de reviews por año")
    plt.xticks(anios, rotation=45)
    plt.tight_layout()
    plt.show()
    input("Presione Enter para continuar...")

# ----------------------- FUNCIONALIDAD 2 -----------------------
def mostrar_evolucion_popularidad_articulos():
    """Muestra una curva de popularidad de los artículos (número de reviews por artículo) ordenados de mayor a menor,
       filtrable por categoría o 'todo'."""
    categoria = input("Ingrese el tipo de producto (ej. 'Video Games', 'Toys and Games', 'Digital Music', 'Musical Instruments') o 'todo': ").strip()

    conn = get_sql_connection()
    cursor = conn.cursor()
    
    if categoria.lower() == "todo":
        query = """
            SELECT product_id, COUNT(*) AS cantidad
            FROM Reviews
            GROUP BY product_id
            ORDER BY cantidad DESC
        """
        cursor.execute(query)
    else:
        query = """
            SELECT p.product_id, COUNT(*) AS cantidad
            FROM Reviews r
            JOIN Productos p ON r.product_id = p.product_id
            JOIN Categorias c ON p.id_category = c.id_category
            WHERE c.category_name = %s
            GROUP BY p.product_id
            ORDER BY cantidad DESC
        """
        cursor.execute(query, (categoria,))
    
    resultados = cursor.fetchall()
    conn.close()
    
    if not resultados:
        print("No se encontraron datos para el tipo de producto especificado.")
        return

    # Para graficar, usamos la posición en ranking como eje x
    ranking = list(range(1, len(resultados)+1))
    cantidades = [row[1] for row in resultados]

    plt.figure()
    plt.plot(ranking, cantidades, marker='o', linestyle='-')
    plt.xlabel("Posición en ranking")
    plt.ylabel("Número de reviews")
    plt.title("Evolución de la popularidad de los artículos")
    plt.tight_layout()
    plt.show()
    input("Presione Enter para continuar...")

# ----------------------- FUNCIONALIDAD 3 -----------------------
def mostrar_histograma_por_nota():
    """Muestra un histograma de la cantidad de reviews agrupadas por nota (overall)."""
    conn = get_sql_connection()
    cursor = conn.cursor()
    query = "SELECT overall, COUNT(*) AS cantidad FROM Reviews GROUP BY overall ORDER BY overall"
    cursor.execute(query)
    resultados = cursor.fetchall()
    conn.close()

    if not resultados:
        print("No se encontraron datos de reviews.")
        return

    notas = [row[0] for row in resultados]
    cantidades = [row[1] for row in resultados]

    plt.figure()
    plt.bar(notas, cantidades, color='salmon')
    plt.xlabel("Nota (overall)")
    plt.ylabel("Número de reviews")
    plt.title("Histograma por nota")
    plt.tight_layout()
    plt.show()
    input("Presione Enter para continuar...")

# ----------------------- FUNCIONALIDAD 4 -----------------------
def mostrar_evolucion_reviews_tiempo_por_categoria():
    """Muestra en una misma gráfica la evolución acumulada de las reviews a lo largo del tiempo para cada categoría."""
    conn = get_sql_connection()
    cursor = conn.cursor()
    
    # Obtener todas las categorías disponibles
    cursor.execute("SELECT category_name FROM Categorias")
    categorias = [row[0] for row in cursor.fetchall()]
    
    plt.figure()
    
    for cat in categorias:
        query = """
            SELECT unixTime, COUNT(*) AS cantidad
            FROM Reviews r
            JOIN Productos p ON r.product_id = p.product_id
            JOIN Categorias c ON p.id_category = c.id_category
            WHERE c.category_name = %s
            GROUP BY unixTime
            ORDER BY unixTime
        """
        cursor.execute(query, (cat,))
        datos = cursor.fetchall()
        if not datos:
            continue
        fechas = [row[0] for row in datos]
        conteos = [row[1] for row in datos]
        
        # Calcular la suma acumulada
        acumulado = np.cumsum(conteos)
        plt.plot(fechas, acumulado, marker='o', label=cat)
    
    conn.close()
    
    plt.xlabel("Fecha")
    plt.ylabel("Número acumulado de reviews")
    plt.title("Evolución acumulada de reviews por categoría")
    plt.legend()
    plt.xticks(rotation=45)
    plt.tight_layout()
    plt.show()
    input("Presione Enter para continuar...")

# ----------------------- FUNCIONALIDAD 5 -----------------------
def mostrar_histograma_reviews_por_usuario():
    """Muestra un histograma donde el eje x es el número de reviews realizadas y el eje y el número de usuarios con esa cantidad."""
    conn = get_sql_connection()
    cursor = conn.cursor()
    query = "SELECT user_id, COUNT(*) AS cantidad FROM Reviews GROUP BY user_id"
    cursor.execute(query)
    datos = cursor.fetchall()
    conn.close()
    
    if not datos:
        print("No se encontraron datos de usuarios.")
        return

    # Construir un diccionario: {cantidad_de_reviews: número_de_usuarios}
    distribucion = {}
    for _, cantidad in datos:
        distribucion[cantidad] = distribucion.get(cantidad, 0) + 1
    
    cantidades_reviews = sorted(distribucion.keys())
    usuarios_por_cantidad = [distribucion[c] for c in cantidades_reviews]
    
    plt.figure()
    plt.bar(cantidades_reviews, usuarios_por_cantidad, color='lightgreen')
    plt.xlabel("Número de reviews realizadas")
    plt.ylabel("Número de usuarios")
    plt.title("Histograma de reviews por usuario")
    plt.tight_layout()
    plt.show()
    input("Presione Enter para continuar...")

# ----------------------- FUNCIONALIDAD 6 -----------------------
def mostrar_nube_palabras_por_categoria():
    """Genera una nube de palabras a partir del campo 'summary' para una categoría específica.
       Solo se consideran palabras de longitud mayor a 3."""
    categoria = input("Ingrese el tipo de producto para la nube de palabras (ej. 'Video Games', 'Toys and Games', 'Digital Music', 'Musical Instruments')(no se permite 'todo'): ").strip()
    if categoria.lower() == "todo":
        print("Debe seleccionar una categoría específica.")
        return

    # Conexión SQL para obtener review_ids de la categoría
    conn = get_sql_connection()
    cursor = conn.cursor()
    query = """
        SELECT r.review_id
        FROM Reviews r
        JOIN Productos p ON r.product_id = p.product_id
        JOIN Categorias c ON p.id_category = c.id_category
        WHERE c.category_name = %s
    """
    cursor.execute(query, (categoria,))
    review_ids = [row[0] for row in cursor.fetchall()]
    conn.close()
    
    if not review_ids:
        print("No se encontraron reviews para la categoría indicada.")
        return

    # Conexión a MongoDB para obtener los summaries
    mongo_client, collection = get_mongo_collection()
    documentos = list(collection.find({"review_id": {"$in": review_ids}}, {"summary": 1, "_id": 0}))
    mongo_client.close()

    corpus = []
    for doc in documentos:
        if "summary" in doc and doc["summary"]:
            # Filtrar palabras de 3 caracteres o menos
            palabras = [palabra.lower() for palabra in doc["summary"].split() if len(palabra) > 3]
            corpus.extend(palabras)
    
   #  if not corpus.strip():
   #      print("No se encontraron textos para generar la nube de palabras.")
   #      return
    frecuencias = Counter(corpus)
    wordcloud = WordCloud(width=800, height=400, background_color="white", repeat=False).generate_from_frequencies(frecuencias)
    
    plt.figure(figsize=(10, 5))
    plt.imshow(wordcloud, interpolation='bilinear')
    plt.axis("off")
    plt.title(f"Nube de palabras para '{categoria}'")
    plt.tight_layout()
    plt.show()
    input("Presione Enter para continuar...")

# ----------------------- FUNCIONALIDAD 7 -----------------------
def mostrar_grafica_adicional():
    """Gráfica adicional: Distribución de la longitud de los summaries de las reviews."""
    # Conexión a MongoDB para obtener todos los summaries
    mongo_client, collection = get_mongo_collection()
    documentos = list(collection.find({}, {"summary": 1, "_id": 0}))
    mongo_client.close()
    
    longitudes = []
    for doc in documentos:
        if "summary" in doc and doc["summary"]:
            longitudes.append(len(doc["summary"].split()))
    
    if not longitudes:
        print("No se encontraron summaries para analizar.")
        return
    
    plt.figure()
    plt.hist(longitudes, bins=30, color='violet', edgecolor='black')
    plt.xlabel("Longitud del summary (número de palabras)")
    plt.ylabel("Frecuencia")
    plt.title("Distribución de la longitud de los summaries")
    plt.tight_layout()
    plt.show()
    input("Presione Enter para continuar...")

# ----------------------- MENÚ PRINCIPAL -----------------------
def menu():
    while True:
        print("\n--- Menú de Visualización ---")
        print("1. Evolución de reviews por años")
        print("2. Evolución de la popularidad de los artículos")
        print("3. Histograma por nota")
        print("4. Evolución acumulada de las reviews a lo largo del tiempo (por categoría)")
        print("5. Histograma de reviews por usuario")
        print("6. Nube de palabras por categoría (campo 'summary')")
        print("7. Gráfica adicional: Distribución de la longitud de los summaries")
        print("8. Salir")
        
        opcion = input("Seleccione una opción (1-8): ").strip()
        
        if opcion == "1":
            mostrar_evolucion_reviews_por_anio()
        elif opcion == "2":
            mostrar_evolucion_popularidad_articulos()
        elif opcion == "3":
            mostrar_histograma_por_nota()
        elif opcion == "4":
            mostrar_evolucion_reviews_tiempo_por_categoria()
        elif opcion == "5":
            mostrar_histograma_reviews_por_usuario()
        elif opcion == "6":
            mostrar_nube_palabras_por_categoria()
        elif opcion == "7":
            mostrar_grafica_adicional()
        elif opcion == "8":
            print("Saliendo del menú. ¡Hasta luego!")
            break
        else:
            print("Opción no válida. Intente nuevamente.")

if __name__ == "__main__":
    menu()
