#Llamada a las librerias

import os
import socket
import subprocess
from colorama import init, Fore, Back, Style
import speedtest
from datetime import datetime
import time
import re

# Listado que se muestra en el menu
def mostrar_menu ():
    print ("\n <<< TESTEO DE RED >>> \n")
    print ("1. Verificar conexion a internet (PING a Google)")
    print ("2. Mostrar IP local ")
    print ("3. Verificación de salida a internet")
    print ("4. Mostrar configuración de internet")
    print ("5. Obtener y testear puerta de enlace")
    print ("6. Medición de latencia en servicio")
    print ("7. Resolucion y latencia en DNS")
    print ("8. Promedio de latencia")
    print ("9. Ping infinito")
    print ("10. Test de velocidad (Descarga/ Subida / Ping)")
    print ("11. Prueba de puertos (TELNET)")
    print ("12. Netstat")
    print ("13. Deteccion de anomalias")
    print ("14. Tracert")
    print ("15. ARP - Tabla de red local")
    print ("16. NSLOOKUP")
    print ("17. Mostrar tabla de ruteos")
    print ("18. Pathping")
    print ("19. Ejecutar IP config COMPLETO")
    print ("20. Ver redes WI-FI y mostrar contraseña")
    print ("21. Salir")

# DNS para testear
DOMINIOS_DNS = [
    "www.google.com",
    "www.cloudflare.com",
    "www.microsoft.com",
    "www.amazon.com",
    "www.wikipedia.org"
]


# 1. Función que realizar ping a 8.8.8.8
def ping_google ():
    while True:
        print("\n Realzando ping a Google...")
        response = os.system ("ping -n 4 8.8.8.8")
        if response == 0:
            print(Fore.GREEN + "Conexión a internet OK"+ Style.RESET_ALL)
        else:
            print(Fore.RED + "Sin conexión" + Style.RESET_ALL)

        accion = preguntar_accion()

        if accion == "1":
            continue
        elif accion == "2":
            break
        elif accion == "3":
            exit()

# 2. Funcion para mostrar IP local
def mostrar_ip_local():
    while True:
        hostname = socket.gethostname()
        ip_local = socket.gethostbyname(hostname)
        print (Fore.GREEN + f"\n Hostname: {hostname}")
        print (f"IP local: {ip_local}" + Style.RESET_ALL)

        accion = preguntar_accion()

        if accion == "1":
            continue
        elif accion == "2":
            break
        elif accion == "3":
            exit()

# 3. Salida a internet
def verificar_internet ():
    while True:
        try:
            socket.create_connection(("8.8.8.8", 53), timeout=5)
            print(Fore.GREEN + "\n Salida a internet correcta." + Style.RESET_ALL)
        except OSError:
            print(Fore.RED + "\n Sin salida a internet." + Style.RESET_ALL)

        accion = preguntar_accion()

        if accion == "1":
            continue
        elif accion == "2":
            break
        elif accion == "3":
            exit()

# 4. Ver configuraciones de red
def mostrar_config_red():
    while True:
        print(Fore.GREEN + "\n Configuraciones de red:")
        subprocess.run("ipconfig", shell=True)
        print(Style.RESET_ALL)

        accion = preguntar_accion()

        if accion == "1":
            continue
        elif accion == "2":
            break
        elif accion == "3":
            exit()

# 5. Obtener y testear puerta de enlace
def obtener_gateway():
    try:
        salida = subprocess.check_output(
             "route print 0.0.0.0", 
              shell=True, 
              text=True,
              errors="ignore"
            )
    
        for linea in salida.splitlines():
            if re.match(r"\s*0\.0\.0\.0\s+0\.0\.0\.0\s+", linea):
              partes = linea.split()
              if len (partes) >=3:
                gateway= partes[2]
                return gateway
            
        return None
    
    except Exception:
        return None
 


def testear_gateway():
    while True:
        gateway = obtener_gateway()
        if gateway:
            print (f"\n Ping a puerta de enlace ({gateway})")
            response = os.system(f"ping -n 4 {gateway}")
            estado = "OK" if response == 0 else "ERROR"
        else:
            print(Fore.RED + "No se puede detectar la puerta de enlace" + Style.RESET_ALL)

        accion = preguntar_accion()

        if accion == "1":
            continue
        elif accion == "2":
            break
        elif accion == "3":
            exit()

# 6. Medicion de latencia
def medicion_latencia():
    while True:
        print("\n Realizando medicion de latencia")
        salida = subprocess.check_output("ping -n 4 8.8.8.8", shell=True, text=True)
        for linea in salida.splitlines():
            if "Media =" in linea:
                print(linea)

        accion = preguntar_accion()

        if accion == "1":
            continue
        elif accion == "2":
            break
        elif accion == "3":
            exit()

# 7. Verificacion de DNS -Resolucion de DNS y latencia en el mismo- 
def verificar_dns():
   while True:
       print ("\n Verificacion de servicio de DNS y posibles latencias en los mismos \n")

       resultados = []

       for dominio in DOMINIOS_DNS:
           inicio = time.time()

           try:
               socket.gethostbyname(dominio)
               latencia = (time.time() - inicio) * 1000
               resultados.append(latencia)

               if latencia <= 40:
                   estado = "NORMAL"
               elif latencia <= 100:
                   estado = "ALTA"
               else:
                   estado = "MUY ALTA"

               print(f"{dominio:<40} -> {estado} ({latencia:.2f} ms)")

           except socket.error:
               print (f"{dominio:<40} -> ERROR")

# Mostrar resueltados de la verificacion de DNS

       if resultados:
           promedio = sum(resultados) / len(resultados)
           print(f"\n Latencia DNS promedio: {promedio: .2f} ms")

           if promedio <= 40:
               print(Fore.GREEN + "Estado de DNS: NORMAL" + Style.RESET_ALL) 
           elif promedio <= 100:
              print(Fore.YELLOW + "Estado de DNS: ALTO" + Style.RESET_ALL)
           else:
              print(Fore.RED + "Estado de DNS: CRITICO" + Style.RESET_ALL)    
       else:
           print(Fore.RED + "\n No se puede resolver ningun dominio." + Style.RESET_ALL)         
                   
       accion = preguntar_accion()

       if accion == "1":
          continue
       elif accion == "2":
           break
       elif accion == "3":
          exit()

#8- Latencia promedio de un servicio
def latencia_promedio(destino):
    salida = subprocess.check_output(
        f"ping -n 4 {"8.8.8.8"}",  shell=True, text=True, errors="ignore"
    )
    for linea in salida.splitlines():
        if "Media =" in linea:
            return linea.split("Media =")[-1].strip()
    return "No disponible."



# 8. Latencia en servicio
def diagnostico_latencia_servicio():
    while True:
      print("\n ===Diagnostico de Latencia en servicio===")

      gateway = obtener_gateway()

      if gateway:
         lat_gateway = latencia_promedio(gateway)
         print(f"Latencia Gateway ({gateway}): {lat_gateway}")
      else:
         print(Fore.RED + "Gateway no detectado." + Style.RESET_ALL)

      lat_dns = latencia_promedio("8.8.8.8")
      print(f"Latencia Internet (8.8.8.8): {lat_dns}")

      try:
         socket.gethostbyname("www.google.com")
         lat_web = latencia_promedio("www.google.com")
         print(f"Latencia web (Google.com): {lat_web}")
      except:
         print("Error resolviendo DNS.")
    
      print("\nDiagnostico final:")
      print("- Gateway bajo (<5 ms): Red local OK.")
      print("- Internet <60ms: Servicio OK")
      print("- >100 ms: Posible degradación")

      accion = preguntar_accion()

      if accion == "1":
        continue
      elif accion == "2":
        break
      elif accion == "3":
        exit()
        
#9. Realizar PING infinito controlado

def ping_infinito(destino):
    while True:
        print(f"\nPing continuo a {destino}")
        print("Presiones CTRL + C para detener proceso\n")

        try:
            proceso = subprocess.Popen(
                ["ping", destino, "-t"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True
            )

            while True:
                linea = proceso.stdout.readline()
                if not linea:
                   break
                print(linea.strip())

        except KeyboardInterrupt:
            print ("\nDeteniendo ping...")
            proceso.terminate()
            proceso.wait()
            print("\nPing detenido")

        accion = preguntar_accion()

        if accion == "1":
         continue
        elif accion == "2":
         break
        elif accion == "3":
         exit()


# 10. Test dce velocidad. 
def test_velocidad():
    while True:
     
     print ("\nEjecutando Test de velocidad... (Este proceso puede demorar de 30 a 60 segundos)\n")

     try:
         st = speedtest.Speedtest()
         st.get_best_server()

         print ("Midiendo descarga...")
         descarga = st.download()

         print ("Midiendo subida...")
         subida = st.upload()

         ping = st.results.ping

         descarga_mbps = descarga /1_000_000
         subida_mbps = subida /1_000_000

         print(f"\nPing: {ping:.2f} ms")
         print(f"Descarga: {descarga_mbps:.2f} Mbps")
         print(f"Subida: {subida_mbps:.2f} Mbps")

     except Exception as e:
         print(Fore.RED + "Error ejecutando medicición" + Style.RESET_ALL)

     accion = preguntar_accion()

     if accion == "1":
        continue
     elif accion == "2":
        break
     elif accion == "3":
        exit()

# 11. Prueba de puertos (TELNET)
def testeo_puertos(destino, puerto):
    while True:
     print(f"\nProbando conexion a {destino}: {puerto}")

     try:
         puerto = int(puerto)
         with socket.create_connection((destino, puerto), timeout=5):
             print("Puerto ABIERTO y accesible")
             print(f"Telnet: {destino}: {puerto} OK")

     except:
         print("Puerto CERRADO e inaccsible")
         print(f"Telnet: {destino}: {puerto} ERROR")


     accion = preguntar_accion()

     if accion == "1":
        continue
     elif accion == "2":
        break
     elif accion == "3":
        exit()

# 12. Mapeos de puertos y sus estados(abierto / cerrado... )
def mostrar_netstat():
    while True:
        print("\nMapeo de puertos abiertos (LISTENING)...\n")
    
        salida = subprocess.check_output("netstat -ano", shell=True, text=True)
        puertos = []

        for linea in salida.splitlines():
            if "LISTENING" in linea:
                partes = linea.split()
                direccion = partes[1]
                pid = partes [-1]

                if ":" in direccion: 
                    puerto = direccion.split(":")[-1]
                    puertos.append((puerto, pid))
                    print(f"Puerto {puerto} | PID{pid}")

            print(f"Puertos abiertos detectados: {len(puertos)}")
            return puertos
    
        accion = preguntar_accion()

        if accion == "1":
         continue
        elif accion == "2":
         break
        elif accion == "3":
          exit()

#13. Deteccion de anomalias
def deteccion_anomalias():
    while True:
        print("\n === DETECCION DE ANOMALIAS \n")

        salida = subprocess.check_output("netstat -ano", shell=True, text=True)

        listening = []
        established = 0
        estados = {}

        for linea in salida.splitlines():
            if "TCP" in linea:
                partes = linea.split()
                estado = partes[-2]

                estados[estado] = estados.get(estado, 0) + 1

                if estado == "ESTABLISHED":
                    established +=1

                if estado == "LISTENING":
                    direccion = partes[1]
                    puerto = direccion.split(":")[-1]
                    listening.append(puerto)

        for puerto in listening:
            if puerto in["21","23","3389","5900","445"]:
                print(f"Puerto sensible abierto:{puerto}")

        if established> 100:
            print(f"Muchas conexiones en ESTABLISHED: {established}")

        for estado, cantidad in estados.items():
            if estado in ["CLOSE_WAIT", "TIME_WAIT"]and cantidad > 50:
                print("Exceso de {estado} ({cantidad})")

        print ("\nResumen de estado TCP:")
        for estado, cantidad in estados.items():
            print(f"{estado}: {cantidad}")

        accion = preguntar_accion()

        if accion == "1":
         continue
        elif accion == "2":
         break
        elif accion == "3":
          exit()

#14- Tracert de 30 saltos
def ejecutar_tracert(destino):
    while True:  
        print(f"\nEjecutando tracer a destino {destino} (Maximo 30 saltos)...\n")
        print("Esto puede demorar unos segundos\n")

        try:
            subprocess.run(
                f"tracert -h 30 {destino}",
                shell= True
                #text=True
            )
            print(f"Tracert (30 saltos) ejecutado a {destino}")
         
    
        except Exception as e:
            print("Error ejecutando treacer!")
            

        accion = preguntar_accion()

        if accion == "1":
         continue
        elif accion == "2":
         break
        elif accion == "3":
          exit()

# 15- ARP - Tabla de red local

def ejecutar_arp():
    while True:
        print("\nTabla ARP (Dispositivos locales): \n")
        subprocess.run("arp -a", shell=True)
        print("ARP Ejecutado!")

        accion = preguntar_accion()

        if accion == "1":
         continue
        elif accion == "2":
         break
        elif accion == "3":
          exit()

#16- NSLOOKUP
def ejecutar_nslookup():
    while True:
        dominio = input("Ingrese dominio: ")
        print(f"\nNSLOOKUP para {dominio}\n")
        subprocess.run(f"nslookup {dominio}", shell=True, )
        print(f"NSLOOKUP ejecutado: {dominio}")

        accion = preguntar_accion()

        if accion == "1":
         continue
        elif accion == "2":
         break
        elif accion == "3":
          exit()

#17- Mostrar tabla de ruteos
def mostrar_rutas():
   while True:
      print("\nTabla de reuteo\n")
      subprocess.run("route print", shell=True)
      print("Route Print ejecutado")

      accion = preguntar_accion()

      if accion == "1":
         continue
      elif accion == "2":
         break
      elif accion == "3":
          exit()


# 18- Mostrar pathping
def ejecutar_pathping(destino):
   while True:
      destino = input("Ingrese su IP o dominio: ")
      print("\nEjecutando pathing (puede tardar varios minutos)")
      print ("No cierre la ventana ya que esto puede demorar varios minutos.\n")
      subprocess.run(f"pathping {destino}", shell=True)
      print("Path ejecutado a {destino}")

      accion = preguntar_accion()

      if accion == "1":
         continue
      elif accion == "2":
         break
      elif accion == "3":
        exit()

#19- IP config completo
def ejecutar_ipconfig():
   while True:
      print("\nIPconfig /all\n")
      subprocess.run("ipconfig /all", shell= True)
      print("IPconfig ejecutado y completo.")

      accion = preguntar_accion()

      if accion == "1":
         continue
      elif accion == "2":
         break
      elif accion == "3":
        exit()

#NETSH
def obtener_redes_wifi_guardadas():
   resultado = subprocess.check_output(
      "netsh wlan show profile",
      shell= True,
      text= True,
      errors="ignore"
   )

   redes = re.findall(r"Perfil de todos los usuarios\s*:\s*(.+)", resultado)
   return redes


#Trae la redes guardadas en la PC
def mostrar_password_wifi(ssid):
   try: 
      resultado = subprocess.check_output(
         f'netsh wlan show profile name = "{ssid}" key=clear',
         shell=True,
         text= True,
         errors= "ignore"
      )

      match = re.search(r"Contenido de la clave\s*:\s*(.+)", resultado)
   
      if match: 
        password = match.group(1)
        print(Fore.GREEN + f"\nConstraseña de '{ssid}': {password}\n " +Style.RESET_ALL)

      else:
        print(f"\nLa red '{ssid}' no tiene contraseña guardada! \n")

   except Exception as e:
       print("\nError obteniendo contraseña Wi-Fi\n")


#20. Redes de wi-fi y contraseña
def netsh_wifi_contraseña():
   while True:
      redes= obtener_redes_wifi_guardadas()

      if not redes:
         print("\nNo se encontraron redes WI-FI guardadas.")
         return
      
      print("\nRedes de wifi guardadas:\n")

      for i, red in enumerate(redes, start=1):
         print(f"{i} - {red}")

      try:
         opcion = int(input("\nSeleccione una red: "))

         if 1 <= opcion <= len(redes):
            ssid = redes[opcion - 1]
            mostrar_password_wifi(ssid)
         else:
            print("\nOpcion Invalida\n")

      except ValueError:
         print("\nEntrada Invalida\n")

      accion = preguntar_accion()

      if accion == "1":
         continue
      elif accion == "2":
         break
      elif accion == "3":
        exit()


# Submenu Seleccion de opcion para cada comando:
def preguntar_accion():
    print("\n Seleccione una acción: ")
    print("1. Repetir prueba.")
    print("2. Volver al menú principal.")
    print("3. Salir del programa.")

    while True:
        opcion = input("Seleccione una opción.")

        if opcion in ["1", "2", "3"]:
            return opcion 
        else:
            print("Opcion invalida")

# Menu de selección de herramienta.
def main ():
    while True:
        mostrar_menu()
        opcion = input("\n Selecciona un opción para usar: ")

        if opcion == "1":
            ping_google()

        elif opcion == "2":
            mostrar_ip_local()

        elif opcion == "3":
            verificar_internet()

        elif opcion == "4":
            mostrar_config_red()

        elif opcion == "5":
            testear_gateway()
        
        elif opcion == "6":
            medicion_latencia()

        elif opcion == "7":
            verificar_dns()

        elif opcion == "8":
            destino = input("Ingrese IP o dominio:")
            diagnostico_latencia_servicio()
        
        elif opcion == "9":
            destino = input("Ingrese IP o dominio: ")
            ping_infinito(destino)

        elif opcion == "10":
            test_velocidad()

        elif opcion == "11":
            destino = input("Ingrese IP o dominio: ")
            puerto=input("Ingrese puerto: ")
            testeo_puertos(destino, puerto)
        
        elif opcion == "12":
            mostrar_netstat()

        elif opcion == "13":
            destino = input("Ingrese IP o dominio: ")
            deteccion_anomalias()
      
        elif opcion == "14":
            destino = input("Ingrese IP o dominio: ")
            ejecutar_tracert(destino)

        elif opcion == "15":
           ejecutar_arp()

        elif opcion == "16":
           ejecutar_nslookup()

        elif opcion == "17":
           mostrar_rutas()

        elif opcion == "18":
           ejecutar_pathping()

        elif opcion == "19":
           ejecutar_ipconfig()

        elif opcion == "20":
           netsh_wifi_contraseña()

        elif opcion == "21":
            print("\n Saliendo del programa...")
            break
        else:
            print("Opción elegida incorrecta, intente nuevamente.")
    
if __name__ == "__main__":
    main()