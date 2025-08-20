#!/usr/bin/env python3
"""
neo4JProyecto.py

Implementa la funcionalidad del apartado 4.1:
- Obtener los N usuarios (por defecto 30) con más reviews.
- Calcular la similitud (correlación de Pearson) entre cada par de usuarios,
  considerando únicamente aquellos artículos evaluados en común.
- Almacenar las similitudes en un fichero auxiliar.
- Cargar en Neo4J los nodos (usuarios) y crear relaciones bidireccionales (SIMILAR)
  con la propiedad 'similarity' entre aquellos usuarios que tienen reviews en común.
- Consultar en Neo4J el usuario con más vecinos (más relaciones).

Además, se implementa el apartado 4.2:
- Solicitar al usuario el tipo de artículo y el número de artículos aleatorios.
- Seleccionar esos artículos (de la tabla Productos, uniendo con Categorias).
- Obtener, para cada uno de esos artículos, todos los usuarios que han consumido/puntuado,
  junto con la nota (overall) y el momento (unixTime y date) de la review.
- Cargar en Neo4J nodos de artículos y usuarios, y crear relaciones entre ellos (tipo REVIEWED)
  que incluyan las propiedades de la review.
- Se limpia la base de datos de Neo4J para evitar conflictos con el apartado anterior.
  
Requisitos:
    - Un fichero de configuración (configuracion.py) que defina:
        MYSQL_HOST, MYSQL_PORT, MYSQL_USER, MYSQL_PASSWORD, MYSQL_DB
        NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD
        TOP_N_USERS (por ejemplo, 30)
    - La librería neo4j (para conectarse a Neo4J)
    - pymysql para conexión a MySQL
"""

import pymysql
import json
import math
from neo4j import GraphDatabase

# Importar parámetros de configuración
import configuracion

# ------------------- FUNCIONES PARA ACCEDER A MYSQL -------------------
def get_mysql_connection():
    """Obtiene una conexión a la base de datos MySQL."""
    conn = pymysql.connect(
        host=configuracion.MYSQL_HOST,
        user=configuracion.MYSQL_USER,
        password=configuracion.MYSQL_PASSWORD,
        database=configuracion.MYSQL_DB,
    )
    return conn

def get_top_users(n):
    """
    Obtiene los 'n' usuarios con más reviews.
    Retorna una lista de diccionarios con keys: user_id, reviewer_id, reviewer_name.
    """
    conn = get_mysql_connection()
    cursor = conn.cursor()
    query = """
        SELECT u.user_id, u.reviewer_id, u.reviewer_name, COUNT(r.review_id) AS num_reviews
        FROM Usuarios u
        JOIN Reviews r ON u.user_id = r.user_id
        GROUP BY u.user_id
        ORDER BY num_reviews DESC
        LIMIT %s
    """
    cursor.execute(query, (n,))
    top_users = []
    for row in cursor.fetchall():
        top_users.append({
            "user_id": row[0],
            "reviewer_id": row[1],
            "reviewer_name": row[2],
            "num_reviews": row[3]
        })
    conn.close()
    return top_users

def get_reviews_for_users(user_ids):
    """
    Dado una lista de user_ids, obtiene todas las reviews correspondientes.
    Retorna un diccionario: {user_id: { product_id: overall, ... }, ... }
    """
    conn = get_mysql_connection()
    cursor = conn.cursor()
    
    user_ids_tuple = tuple(user_ids)
    query = "SELECT user_id, product_id, overall FROM Reviews WHERE user_id IN %s"
    cursor.execute(query, (user_ids_tuple,))
    
    user_ratings = {uid: {} for uid in user_ids}
    for row in cursor.fetchall():
        user_id, product_id, overall = row
        user_ratings[user_id][product_id] = overall
    
    conn.close()
    return user_ratings

# ------------------- FUNCIÓN PARA CALCULAR SIMILITUD (CORRELACIÓN DE PEARSON) -------------------
def pearson_correlation(ratings_u, ratings_v):
    """
    Calcula la correlación de Pearson entre dos usuarios.
    ratings_u y ratings_v son diccionarios: { product_id: overall, ... }.
    Se considera solo el conjunto de productos en común.
    Retorna la correlación o None si no hay productos en común.
    """
    productos_comunes = set(ratings_u.keys()).intersection(set(ratings_v.keys()))
    if not productos_comunes:
        return None

    r_ui = [ratings_u[pid] for pid in productos_comunes]
    r_vi = [ratings_v[pid] for pid in productos_comunes]
    mean_u = sum(r_ui) / len(r_ui)
    mean_v = sum(r_vi) / len(r_vi)
    numerador = sum((ru - mean_u) * (rv - mean_v) for ru, rv in zip(r_ui, r_vi))
    suma_cuadrados_u = sum((ru - mean_u) ** 2 for ru in r_ui)
    suma_cuadrados_v = sum((rv - mean_v) ** 2 for rv in r_vi)
    denominador = math.sqrt(suma_cuadrados_u) * math.sqrt(suma_cuadrados_v)
    if denominador == 0:
        return 0
    return numerador / denominador

def compute_user_similarities(top_users):
    """
    Calcula la similitud entre cada par de usuarios en top_users (sin duplicados),
    utilizando la correlación de Pearson sobre los productos en común.
    Guarda el resultado en "user_similarities.json" y retorna una lista de relaciones.
    """
    user_ids = [user["user_id"] for user in top_users]
    user_ratings = get_reviews_for_users(user_ids)
    
    similarities = []
    for i in range(len(top_users)):
        for j in range(i + 1, len(top_users)):
            uid1 = top_users[i]["user_id"]
            uid2 = top_users[j]["user_id"]
            sim = pearson_correlation(user_ratings[uid1], user_ratings[uid2])
            if sim is not None:
                similarities.append({
                    "user1": uid1,
                    "user2": uid2,
                    "similarity": sim
                })
    
    with open("user_similarities.json", "w", encoding="utf-8") as f:
        json.dump(similarities, f, indent=4)
    
    return similarities

# ------------------- CONEXIÓN A NEO4J Y CARGA DE DATOS -------------------
def get_neo4j_driver():
    """Obtiene el driver para conectarse a Neo4J."""
    driver = GraphDatabase.driver(configuracion.NEO4J_URI, auth=(configuracion.NEO4J_USER, configuracion.NEO4J_PASSWORD))
    return driver

def load_similarities_into_neo4j(top_users, similarities):
    """
    Crea nodos para cada usuario y relaciones SIMILAR (bidireccionales) con la propiedad 'similarity'
    entre cada par de usuarios que tienen reviews en común.
    Se limpia la base de datos de Neo4J previamente.
    """
    driver = get_neo4j_driver()
    with driver.session() as session:
        session.run("MATCH (n) DETACH DELETE n")
    
    with driver.session() as session:
        for user in top_users:
            session.run(
                "CREATE (u:User {user_id: $user_id, reviewer_id: $reviewer_id, reviewer_name: $reviewer_name})",
                user_id=user["user_id"],
                reviewer_id=user["reviewer_id"],
                reviewer_name=user["reviewer_name"]
            )
    
    with driver.session() as session:
        for rel in similarities:
            session.run(
                """
                MATCH (u1:User {user_id: $uid1}), (u2:User {user_id: $uid2})
                CREATE (u1)-[:SIMILAR {similarity: $similarity}]->(u2)
                CREATE (u2)-[:SIMILAR {similarity: $similarity}]->(u1)
                """,
                uid1=rel["user1"],
                uid2=rel["user2"],
                similarity=rel["similarity"]
            )
    driver.close()
    print("Similitudes cargadas en Neo4J exitosamente.")

def query_user_with_most_neighbors():
    """
    Consulta en Neo4J para obtener el usuario con más vecinos (más relaciones SIMILAR)
    e imprime el resultado.
    """
    driver = get_neo4j_driver()
    with driver.session() as session:
        result = session.run(
            """
            MATCH (u:User)-[r:SIMILAR]-()
            RETURN u.user_id AS user_id, u.reviewer_name AS reviewer_name, count(r) AS num_neighbors
            ORDER BY num_neighbors DESC
            LIMIT 1
            """
        )
        record = result.single()
        if record:
            print("Usuario con más vecinos:")
            print(f"User ID: {record['user_id']}, Reviewer Name: {record['reviewer_name']}, Número de vecinos: {record['num_neighbors']}")
        else:
            print("No se encontraron usuarios en Neo4J.")
    driver.close()

# ------------------- FUNCIONALIDAD 4.2: ENLACES ENTRE USUARIOS Y ARTÍCULOS -------------------
def query_random_articles_by_category(category, num_articles):
    """
    Selecciona num_articles aleatorios de la categoría indicada.
    Retorna una lista de product_id.
    """
    conn = get_mysql_connection()
    cursor = conn.cursor()
    query = """
        SELECT p.product_id
        FROM Productos p
        JOIN Categorias c ON p.id_category = c.id_category
        WHERE c.category_name = %s
        ORDER BY RAND()
        LIMIT %s
    """
    cursor.execute(query, (category, num_articles))
    articles = [row[0] for row in cursor.fetchall()]
    conn.close()
    return articles

def query_reviews_for_articles(article_ids):
    """
    Dada una lista de product_ids, obtiene todas las reviews correspondientes.
    Retorna una lista de diccionarios con keys: product_id, user_id, overall, unixTime, date.
    """
    if not article_ids:
        return []
    conn = get_mysql_connection()
    cursor = conn.cursor()
    article_ids_tuple = tuple(article_ids)
    query = "SELECT product_id, user_id, overall, unixTime, date FROM Reviews WHERE product_id IN %s"
    cursor.execute(query, (article_ids_tuple,))
    reviews = []
    for row in cursor.fetchall():
        reviews.append({
            "product_id": row[0],
            "user_id": row[1],
            "overall": row[2],
            "unixTime": row[3],
            "date": row[4]
        })
    conn.close()
    return reviews

def load_user_article_links_into_neo4j(articles, review_links):
    """
    Crea nodos de artículos y usuarios, y relaciones REVIEWED que incluyen
    las propiedades: overall, unixTime y date.
    Se parte de una base de datos limpia (se eliminan todos los nodos previamente).
    """
    driver = get_neo4j_driver()
    with driver.session() as session:
        session.run("MATCH (n) DETACH DELETE n")
        
        # Crear nodos de artículo
        for product_id in articles:
            session.run("CREATE (a:Article {product_id: $product_id})", product_id=product_id)
        
        # Crear nodos de usuario (únicos) a partir de las reviews
        user_ids = {review["user_id"] for review in review_links}
        for user_id in user_ids:
            session.run("CREATE (u:User {user_id: $user_id})", user_id=user_id)
        
        # Crear relaciones entre el usuario y el artículo con propiedades adicionales
        for review in review_links:
            session.run(
                """
                MATCH (u:User {user_id: $user_id}), (a:Article {product_id: $product_id})
                CREATE (u)-[:REVIEWED {overall: $overall, unixTime: $unixTime, date: $date}]->(a)
                """,
                user_id=review["user_id"],
                product_id=review["product_id"],
                overall=review["overall"],
                unixTime=review["unixTime"],
                date=str(review["date"])  # Convertimos a string si es necesario
            )
    driver.close()
    print("Enlaces entre usuarios y artículos cargados en Neo4J exitosamente.")

def load_user_article_relationships():
    """
    Funcionalidad 4.2:
      - Solicita al usuario el tipo de artículo y el número de artículos a seleccionar aleatoriamente.
      - Obtiene los artículos y sus reviews.
      - Carga en Neo4J los nodos de artículo y usuario, junto con las relaciones REVIEWED.
      - Muestra un mensaje al finalizar para que el usuario consulte la visualización.
    """
    category = input("Ingrese el tipo de artículo (ej. 'Video Games', 'Toys and Games', etc.): ").strip()
    num_articles_input = input("Ingrese el número de artículos a seleccionar aleatoriamente: ").strip()
    try:
        num_articles = int(num_articles_input)
    except ValueError:
        print("Número inválido, se usará 1 artículo.")
        num_articles = 1
    
    random_articles = query_random_articles_by_category(category, num_articles)
    if not random_articles:
        print("No se encontraron artículos para la categoría especificada.")
        return
    print(f"Artículos seleccionados (product_id): {random_articles}")
    
    review_links = query_reviews_for_articles(random_articles)
    if not review_links:
        print("No se encontraron reviews para los artículos seleccionados.")
        return
    
    load_user_article_links_into_neo4j(random_articles, review_links)

# ------------------- FUNCIONALIDAD 4.3: USUARIOS CON MÚLTIPLES TIPOS DE ARTÍCULO -------------------
def get_first_400_users_by_name():
    """
    Obtiene los primeros 400 usuarios ordenados por reviewer_name.
    Retorna una lista de diccionarios con keys: user_id, reviewer_id, reviewer_name.
    """
    conn = get_mysql_connection()
    cursor = conn.cursor()
    query = "SELECT user_id, reviewer_id, reviewer_name FROM Usuarios ORDER BY reviewer_name LIMIT 400"
    cursor.execute(query)
    users = []
    for row in cursor.fetchall():
        users.append({
            "user_id": row[0],
            "reviewer_id": row[1],
            "reviewer_name": row[2]
        })
    conn.close()
    return users

def get_user_categories(user_id):
    """
    Para un usuario dado (user_id), obtiene las categorías de los artículos que ha puntuado
    y el número de reviews por cada categoría.
    Retorna una lista de diccionarios con keys: id_category, category_name, count.
    """
    conn = get_mysql_connection()
    cursor = conn.cursor()
    query = """
        SELECT c.id_category, c.category_name, COUNT(r.review_id) as count_reviews
        FROM Reviews r
        JOIN Productos p ON r.product_id = p.product_id
        JOIN Categorias c ON p.id_category = c.id_category
        WHERE r.user_id = %s
        GROUP BY c.id_category, c.category_name
    """
    cursor.execute(query, (user_id,))
    categories = []
    for row in cursor.fetchall():
        categories.append({
            "id_category": row[0],
            "category_name": row[1],
            "count": row[2]
        })
    conn.close()
    return categories

def load_user_category_relationships():
    """
    Funcionalidad 4.3:
      - Selecciona los primeros 400 usuarios (ordenados por nombre).
      - Para aquellos que hayan puntuado artículos de dos o más categorías,
        crea en Neo4J nodos para el usuario y para cada categoría (tipo de artículo).
      - Crea relaciones (CONSUMED) entre el usuario y la categoría con la propiedad 'count'
        que indica el número de artículos consumidos en ese tipo.
      - Se limpia previamente la base de datos de Neo4J para evitar conflictos.
    """
    # Obtener los primeros 400 usuarios ordenados por nombre
    users_400 = get_first_400_users_by_name()
    # Filtrar usuarios que han puntuado artículos en más de un tipo
    users_multitype = []
    user_categories = {}  # Diccionario: {user_id: list of category dicts}
    for user in users_400:
        cats = get_user_categories(user["user_id"])
        if len(cats) >= 2:  # Usuario con más de un tipo de artículo
            users_multitype.append(user)
            user_categories[user["user_id"]] = cats

    if not users_multitype:
        print("No se encontraron usuarios que hayan puntuado artículos de más de un tipo.")
        return

    # Conexión a Neo4J: Limpiar la base de datos para este apartado
    driver = get_neo4j_driver()
    with driver.session() as session:
        session.run("MATCH (n) DETACH DELETE n")
    
    # Crear nodos para las categorías de artículos (usando MERGE para evitar duplicados)
    # Vamos a insertar primero los nodos de categorías (tipos) que aparecen en nuestros datos
    categories_set = {}  # {id_category: category_name}
    for cats in user_categories.values():
        for cat in cats:
            categories_set[cat["id_category"]] = cat["category_name"]
    with driver.session() as session:
        for id_category, category_name in categories_set.items():
            session.run(
                "MERGE (c:Category {id_category: $id_category}) SET c.category_name = $category_name",
                id_category=id_category,
                category_name=category_name
            )
    
    # Crear nodos para los usuarios (de los seleccionados)
    with driver.session() as session:
        for user in users_multitype:
            session.run(
                "CREATE (u:User {user_id: $user_id, reviewer_id: $reviewer_id, reviewer_name: $reviewer_name})",
                user_id=user["user_id"],
                reviewer_id=user["reviewer_id"],
                reviewer_name=user["reviewer_name"]
            )
    
    # Crear relaciones entre usuario y categoría con la propiedad 'count'
    with driver.session() as session:
        for user in users_multitype:
            uid = user["user_id"]
            cats = user_categories.get(uid, [])
            for cat in cats:
                session.run(
                    """
                    MATCH (u:User {user_id: $user_id}), (c:Category {id_category: $id_category})
                    CREATE (u)-[:CONSUMED {count: $count}]->(c)
                    """,
                    user_id=uid,
                    id_category=cat["id_category"],
                    count=cat["count"]
                )
    driver.close()
    print("En Neo4J se han cargado los nodos de usuarios y categorías con las relaciones (CONSUMED).")

    
# ------------------- FUNCIONALIDAD 4.4: ARTÍCULOS POPULARES Y CÁLCULO DE ARTÍCULOS EN COMÚN ENTRE USUARIOS -------------------
def query_popular_articles():
    """
    Selecciona los 5 artículos más populares que tengan menos de 40 reviews.
    Retorna una lista de diccionarios con keys: product_id y review_count.
    """
    conn = get_mysql_connection()
    cursor = conn.cursor()
    query = """
        SELECT product_id, COUNT(review_id) AS review_count
        FROM Reviews
        GROUP BY product_id
        HAVING review_count < 40
        ORDER BY review_count DESC
        LIMIT 5
    """
    cursor.execute(query)
    articles = []
    for row in cursor.fetchall():
        articles.append({
            "product_id": row[0],
            "review_count": row[1]
        })
    conn.close()
    return articles

def query_reviews_for_popular_articles(article_ids):
    """
    Dada una lista de product_ids, obtiene todas las reviews correspondientes.
    Retorna una lista de diccionarios con keys: product_id, user_id, overall, unixTime, date.
    """
    if not article_ids:
        return []
    conn = get_mysql_connection()
    cursor = conn.cursor()
    article_ids_tuple = tuple(article_ids)
    query = "SELECT product_id, user_id, overall, unixTime, date FROM Reviews WHERE product_id IN %s"
    cursor.execute(query, (article_ids_tuple,))
    reviews = []
    for row in cursor.fetchall():
        reviews.append({
            "product_id": row[0],
            "user_id": row[1],
            "overall": row[2],
            "unixTime": row[3],
            "date": row[4]
        })
    conn.close()
    return reviews

def load_popular_articles_and_users():
    """
    Funcionalidad 4.4:
    - Selecciona los 5 artículos más populares (con menos de 40 reviews).
    - Carga en Neo4J esos 5 artículos y todos los usuarios que los han puntuado,
      creando nodos de artículo (con propiedad review_count), nodos de usuario y relaciones REVIEWED.
    - Se limpia la base de datos de Neo4J previamente para este apartado.
    """
    # 1. Obtener los 5 artículos populares
    articles = query_popular_articles()
    if not articles:
        print("No se encontraron artículos populares con menos de 40 reviews.")
        return
    product_ids = [article["product_id"] for article in articles]
    
    # 2. Obtener las reviews asociadas a esos artículos
    reviews = query_reviews_for_popular_articles(product_ids)
    if not reviews:
        print("No se encontraron reviews para los artículos seleccionados.")
        return
    
    # 3. Obtener todos los usuarios que han puntuado alguno de esos artículos
    user_set = {review["user_id"] for review in reviews}
    
    # 4. Cargar en Neo4J: limpiar la base de datos, crear nodos y relaciones
    driver = get_neo4j_driver()
    with driver.session() as session:
        # Limpiar toda la base de datos en Neo4J
        session.run("MATCH (n) DETACH DELETE n")
        
        # Crear nodos de artículo
        for article in articles:
            session.run(
                "CREATE (a:Article {product_id: $product_id, review_count: $review_count})",
                product_id=article["product_id"],
                review_count=article["review_count"]
            )
        
        # Crear nodos de usuario
        for uid in user_set:
            session.run("CREATE (u:User {user_id: $user_id})", user_id=uid)
        
        # Crear relaciones REVIEWED desde cada usuario hacia los artículos que han revisado
        for review in reviews:
            session.run(
                """
                MATCH (u:User {user_id: $user_id}), (a:Article {product_id: $product_id})
                CREATE (u)-[:REVIEWED {overall: $overall, unixTime: $unixTime, date: $date}]->(a)
                """,
                user_id=review["user_id"],
                product_id=review["product_id"],
                overall=review["overall"],
                unixTime=review["unixTime"],
                date=str(review["date"])  # Se convierte a string para evitar problemas de formato
            )
    driver.close()
    print("Artículos populares y usuarios relacionados cargados en Neo4J exitosamente.")


# ------------------- FUNCIÓN MAIN -------------------
def menu():
    while True:
        print("\n--- Menú de Funcionalidades ---")
        print("1. Apartado 4.1: Similitudes entre usuarios")
        print("2. Apartado 4.2: Enlaces entre usuarios y artículos")
        print("3. Apartado 4.3: Usuarios que han visto más de un tipo de artículo")
        print("4. Apartado 4.4: Artículos populares y usuarios")
        print("5. Salir")
        opcion = input("Seleccione la opción deseada (1-5): ").strip()
        
        if opcion == "1":
            # Funcionalidad 4.1: Similitudes entre usuarios
            top_n = getattr(configuracion, "TOP_N_USERS", 30)
            print(f"\nObteniendo los {top_n} usuarios con más reviews...")
            top_users = get_top_users(top_n)
            print("Calculando similitudes entre usuarios...")
            similarities = compute_user_similarities(top_users)
            print(f"Se han calculado {len(similarities)} similitudes (entre pares con artículos en común).")
            print("Cargando datos de similitud en Neo4J...")
            load_similarities_into_neo4j(top_users, similarities)
            print("Consultando el usuario con más vecinos en Neo4J...")
            query_user_with_most_neighbors()
            print("Proceso 4.1 completado.")
        
        elif opcion == "2":
            # Funcionalidad 4.2: Enlaces entre usuarios y artículos
            print("\nEjecutando el apartado 4.2: Enlaces entre usuarios y artículos.")
            load_user_article_relationships()
            print("Proceso 4.2 completado.")
        
        elif opcion == "3":
            # Funcionalidad 4.3: Usuarios que han visto más de un tipo de artículo
            print("\nEjecutando el apartado 4.3: Usuarios que han visto más de un tipo de artículo.")
            load_user_category_relationships()
            print("Proceso 4.3 completado.")
        
        elif opcion == "4":
            # Funcionalidad 4.4: Artículos populares y usuarios
            print("\nEjecutando el apartado 4.4: Artículos populares y usuarios.")
            load_popular_articles_and_users()
            print("Proceso 4.4 completado.")
        
        elif opcion == "5":
            print("\nSaliendo del menú. ¡Hasta luego!")
            break
        
        else:
            print("Opción no válida. Inténtelo nuevamente.")

if __name__ == "__main__":
    menu()
