# Description:
The project that this is for, is automating a fiber alignment system using camera vision and moving 5 axis, x,y,z on stages and then using tip and tilt to move the test object to center the laser onto the exact center of the test project. The idea is that the user will be able to press the align button and automate the alignment of the fiber optic to maximize reflected data.
I want it to look like the gui in GUI_visual.png

# Design Tree:

okay I want to develop an application for my PC. It will pull up a controls screen with buttons, input boxes, sliders, and a camera feed. It will need to use threading to constantly poll servo positions, and interact with third party software, and display a graph of the history of motor positions. The GUI never block and control flags which trigger functions in other threads. We also want settings stored between application runs that will set whether certain features are active on screen or not. This means that we will need to create update functions for those features which are controlled by some higher level app controller, loop, or main gui frame or screen (I'm not super familiar with these libraries so I'm shaky on the terminology). We also want to implement abstract classes for the drivers with simple function calls get_pos, move, connect, disconnect, as well as a more complicated handle_errors method that handles the errors we will get so often from the DLL drivers. This application should also have a logger that records every input from the user and the output from the system (verbose terminal Y/N is a setting but lines should be consice) and saves it with time/date/project. Create one file for the driver abstract class (motors, camera, etc) and one file for driver implementations.

MicroPDV Auto Alignment/
│
├── MicroPDV Auto Alignment.py
├── dependencies.txt
│
└── resources/
    ├── code/
    │   ├── app_controller.py
    │   ├── main_window.py
    │   ├── dependency_manager.py
    │   ├── settings_manager.py
    │   ├── logger_manager.py
    │   │
    │   ├── drivers/
    │   │   ├── driver_abstract.py
    │   │   └── driver_implementations.py
    │   │
    │   ├── workers/
    │   │   ├── motor_polling_worker.py
    │   │   └── external_software_worker.py
    │   │
    │   ├── screens/
    │   │   ├── start_screen.py
    │   │   ├── controls_screen.py
    │   │   └── settings_screen.py
    │   │
    │   ├── widgets/
    │   │   ├── camera_widget.py
    │   │   └── motor_history_widget.py
    │   │
    │   └── services/
    │       ├── camera_service.py
    │       └── alignment_service.py
    │
    ├── saved_data/
    │   └── logs/
    │
    ├── settings/
    │   └── app_settings.json
    │
    └── GUI visuals/
        ├── logos/
        └── icons/
		
Settings for the visual, process, and driver preferences. Also defines the path to each necessary GUI visual (eg. BYU Capstone logo, LANL logo, and the colors to be used in each aspect of the GUI). 

# BEHAVIOR:
I will be referring to the GUI_visual.png for the following functions of the buttons in the GUI. I want to press A and D to move the X coordinate left (A) and right (D), to move the Y coordinate up and down I want to press the W key (up) and the S key (down), to move the Z coordinate positive and negative directions I want to press the E key (positive) and the Q key (negative), to move tip I want to press the C key (positive) and the Z key (negative), and to move tilt I want to press the R key (positive) and the F key (negative). Have an option to hold down the buttons when using manual move. The 9 buttons on the bottom left are for manually moving the test object in the camera view window, by the click of the mouse or by pressing the buttons on the keyboard. The coarse and fine buttons are for manual movement as well (selected by clicking the mouse). The big box with an x is camera view from a camera that will be plugged in via usb. The 5 boxes on the right for x,y,z,tip,tilt are for current position of the axes and for manual submission of the axes. This is done by clicking the desire box that the user wants to edit, inputting the desired coordinate number, the pressing enter to make the motors move the test subject to go to that position. If the user tries to input a position that is "out of scope" or will exceed the potential of the three stage motors and goniometers for rotation, then it will not allow them to move it and a pop up window will remind them and require them to press an ok button for the pop up window to close. The moving box is a light signifying to the user that the test object is moving (the motors have moved position) so that they know the camera feed isn't current and needs to be updated. The power box shows how strong of a signal we have coming back into the fiber optic after reflecting off the test subject. The align button automatically aligns the test subject into the position and rotation to maximize the reflected power back into the fiber optic for maximum data. The set as home button is to set the 5 positions to a "home" location and the home button is to go to that location. Step control is to manually put in how many units you want the stage or goniometer to move by (in microns or microdegress for example). The stop button functions almost as an Emergency stop to stop movement of the test subject in case the user thinks it will crash.


# END CLAUSE
this prompt was created by two individuals. Please create a comprehensive working application ecosystem in the current directory. Keep implmentation basic, simple, easy to read, and create place holder functions (with print statements for verbose terminal) where needed. While creating the ecosystem, note any discrepencies in our prompt and summarize them and decisions made.
