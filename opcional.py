
import pymysql
import numpy as np
import pandas as pd
from sklearn.neighbors import KNeighborsRegressor
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_squared_error
from configuracion import MYSQL_HOST, MYSQL_USER, MYSQL_PASSWORD, MYSQL_DB
import math


def cargar_datos():
    conn = pymysql.connect(
        host=MYSQL_HOST,
        user=MYSQL_USER,
        password=MYSQL_PASSWORD,
        database=MYSQL_DB
    )
    cursor = conn.cursor()

    cursor.execute("SELECT user_id FROM Usuarios")
    usuarios = [row[0] for row in cursor.fetchall()]

    cursor.execute("SELECT product_id FROM Productos")
    productos = [row[0] for row in cursor.fetchall()]

    ratings_matrix = pd.DataFrame(0, index=usuarios, columns=productos)

    cursor.execute("SELECT user_id, product_id, overall FROM Reviews")
    for user_id, product_id, overall in cursor.fetchall():
        ratings_matrix.at[user_id, product_id] = overall

    cursor.close()
    conn.close()
    return ratings_matrix


def recomendar_producto(ratings_matrix, user_input):
    if user_input not in ratings_matrix.index:
        print("El ID de usuario no existe.")
        return

    user_vector = ratings_matrix.loc[user_input].copy()
    ratings_matrix = ratings_matrix.drop(index=user_input)

    X_train = ratings_matrix.values
    max_vecinos = len(X_train)
    n_vecinos = 5

    while n_vecinos <= max_vecinos:
        knn = KNeighborsRegressor(n_neighbors=n_vecinos, metric='euclidean')
        knn.fit(X_train, X_train)
        predicted_vector = knn.predict([user_vector.values])[0]

        no_valorados = user_vector[user_vector == 0].index
        predicciones_filtradas = {
            prod: predicted_vector[ratings_matrix.columns.get_loc(prod)]
            for prod in no_valorados
            if predicted_vector[ratings_matrix.columns.get_loc(prod)] != 0
        }

        if predicciones_filtradas:
            producto_recomendado = max(predicciones_filtradas, key=predicciones_filtradas.get)
            print(f"\nProducto recomendado para el usuario {user_input} es: {producto_recomendado} "
                  f"con score predicho {predicciones_filtradas[producto_recomendado]:.2f} "
                  f"(usando {n_vecinos} vecinos)")
            return
        else:
            n_vecinos += 1

def evaluar_modelo(ratings_matrix):
    usuarios = ratings_matrix.index.tolist()
    usuarios = usuarios[:int(len(usuarios) * 0.5)]  # Usamos solo la mitad de los usuarios para la evaluación ya que sino tarda demasiado en ejecutar
    # División train/test (80% entrenamiento, 20% prueba)
    train_users, test_users = train_test_split(usuarios, test_size=0.2, random_state=42)
    X_train = ratings_matrix.loc[train_users]
    X_test = ratings_matrix.loc[test_users]

    # Entrenamos el modelo
    knn = KNeighborsRegressor(n_neighbors=5, metric='euclidean')
    knn.fit(X_train.values, X_train.values)

    # Predecimos para los usuarios del test
    predicted = knn.predict(X_test.values)

    # Calculamos el error (RMSE) para todos los ratings
    squared_errors = []

    total_elements = 0  # Contador de elementos en la matriz de test

    for i, idx in enumerate(X_test.index):
        original = X_test.loc[idx]
        prediction = predicted[i]

        # Comparamos todas las posiciones
        for j, val in enumerate(original):
            squared_errors.append((prediction[j] - val) ** 2)
            total_elements += 1  # Contamos cada elemento comparado

    if total_elements > 0:
        rmse = math.sqrt(np.sum(squared_errors) / total_elements)  # Promedio de errores cuadrados
        print(f"\nEvaluación automática del modelo con K=5 vecinos:")
        print(f"RMSE (error cuadrático medio): {rmse:.4f}")



def menu():
    ratings_matrix = cargar_datos()

    while True:
        print("\n--- MENÚ DE SISTEMA DE RECOMENDACIÓN ---")
        print("1. Recomendar producto a un usuario")
        print("2. Evaluar modelo (RMSE)")
        print("3. Salir")

        opcion = input("Selecciona una opción (1-3): ")

        if opcion == '1':
            try:
                user_input = int(input("Introduce tu ID de usuario: "))
                recomendar_producto(ratings_matrix, user_input)
            except ValueError:
                print("ID inválido.")
        elif opcion == '2':
            evaluar_modelo(ratings_matrix)
        elif opcion == '3':
            print("¡Hasta luego!")
            break
        else:
            print("Opción no válida. Intenta de nuevo.")


if __name__ == "__main__":
    menu()
