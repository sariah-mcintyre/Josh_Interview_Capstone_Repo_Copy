This Design Tree is my vision for the software architecture. It designed so that the highest level file is the 
"executable" script and imports all files listed as its direct branches and those files import their direct 
branches and so on. Additional imports my otherwise be specified. All json files will be imported into each 
relevant file. For installation, the highest level file will be saved to a storage location in the same folder as 
the "MicroPDV Resources" folder. Every other file will be saved inside "MicroPDV resources/code", 
"MicroPDV resources/Saved Data", or "MicroPDV resources/Settings".
 
# Design Tree:
 
  **MicroPDV Auto Alignment.py**
  
    - Main executable script. This file will "run" the program.
   
  **Driver_Class.py as dc**
  
    - Defines the abstract class used for class instantiation for interfacing unique hardware with GUI controls.
   
  **Drivers.py as d**
  
    - Defines each driver class for each specific hardware by inheriting the driver family class. Driver functions will control the hardware actuation and acquisition (motors, sensors, etc.).
   
  **GUI.py**
  
    - Defines functions relating to the user level GUI operation. This defines the interface between the user with the real time display, the controls which will send commands to the drivers, and the settings.
   
  **GUI_utils.py as gu**
  
    - A collection of helper functions for the GUI such as visual features (sliders, buttons, etc.) or back end features (saving settings, processing a command, etc.).
   
  **Testing.py as test**
  
    - A collection of sub tests. Tests should be created to be simple and run feedback through the command line instead of the GUI. Tests should be designed to test the functionality of isolated GUI features, driver features, or the integration of either.
   
  **Settings.json**
  
    - Settings for the visual, process, and driver preferences.
 
 
*We will also want to pass off each python library used with LANL software security.*
*We may also create files like Driver_utils.py as du or Testing_utils.py as tu or similar as needed.*
