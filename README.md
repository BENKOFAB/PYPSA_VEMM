# Introduction 
TODO: Give a short introduction of your project. Let this section explain the objectives or the motivation behind this project. 

# Getting Started
TODO: Guide users through getting your code up and running on their own system. In this section you can talk about:
1.	Installation process
2.	Software dependencies
3.	Latest releases
4.	API references


# Erklärung des Workflows 

## 1.Holen der Datenkatalogs-Basisdaten
 im Datenkatalog D:\VEMM\Fabian\Model_datacatalog_v3 wurde eine initialle AUfbereitung der daten gemacht (dort den ordner results) 
KOPIERE diese nach NEU\input_dataformodell
   
   -> dort liegen die daten für die modellierung (für alle jahre 2016-2060)
   

## 2. Datentransfer in die jahresordner der Modellierung
Die Daten aus dem input_dataformodell werden in die jahresordner MODEL/yy/input kopiert.
Dazu gibt es 2 python-skripte:

#### 2a. DQ_to_csvforyear.py

- *python code/DQ_to_csvforyear.py*
schreibt nach NEU/MODEL

- *python code/DQ_to_csvforyear.py MODEL_test*
schreibt nach NEU/MODEL_test 
   (mit TEST_COUNTRIES-Filter) (AT,DE,A1,A2)

#### 2b.  DQ_to_csvforyear_profiles.py

- *python code/DQ_to_csvforyear_profiles.py*
schreibt nach NEU/MODEL

- *python code/DQ_to_csvforyear_profiles.py --years 2040-2040*
schreibt nur das Jahr 2040 nach NEU/MODEL

- *python code/DQ_to_csvforyear_profiles.py --model-dirs MODEL_test*
schreibt nach NEU/MODEL_test
   (default: step = 169)


**2a u 2b schreiben die Daten in die Jahresordner MODEL/yy/input. Diese Daten eignen sich für die Modellierung.**

## 3. Pypsa code ... 

# vor testing use 2040 as test year - die anderen noch nicht befüllt

# Build and Test
TODO: Describe and show how to build your code and run the tests. 

# Contribute
TODO: Explain how other users and developers can contribute to make your code better. 

If you want to learn more about creating good readme files then refer the following [guidelines](https://docs.microsoft.com/en-us/azure/devops/repos/git/create-a-readme?view=azure-devops). You can also seek inspiration from the below readme files:
- [ASP.NET Core](https://github.com/aspnet/Home)
- [Visual Studio Code](https://github.com/Microsoft/vscode)
- [Chakra Core](https://github.com/Microsoft/ChakraCore)