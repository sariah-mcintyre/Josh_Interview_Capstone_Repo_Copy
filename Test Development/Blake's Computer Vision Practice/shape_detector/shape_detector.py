import cv2

# variables
BLUR_SIZE = 5       # size of the Gaussian blur kernel
THRESHOLD = 120     # threshold value for binary thresholding
MAX_VALUE = 255     # maximum value for binary thresholding
CONTOUR_COLOR = (0, 255, 0)  # color for drawing contours (BGR format)
CONTOUR_THICKNESS = 2  # thickness of the contour lines
CONTOUR_AREA_THRESHOLD = 5000  # minimum area of contours to be considered significant
CENTROID_COLOR = (255, 0, 0)  # color for drawing centroids (BGR format)
CENTROID_POINT_RADIUS = 5  # radius of the centroid point
SHAPE_TEXT_OFFSET_X = 10  # horizontal offset for shape text display
SHAPE_TEXT_OFFSET_Y = -10  # vertical offset for shape text display
SHAPE_TEXT_SIZE = 0.6  # font size for shape text display
SHAPE_TEXT_STROKE_WIDTH = 2  # stroke width for shape text display
EPSILON_FACTOR = 0.02  # factor for contour approximation
SHAPES = {
    3: "Triangle",
    4: "rectangle",
    5: "Pentagon",
    6: "Hexagon",
    7: "Heptagon",
}

shapes_on_screen = []  # list to store detected shapes on the screen
last_shapes_on_screen = []  # list to store the shapes from the previous frame
    
# initialize the webcam (0 for iPhone, 1 for built-in webcam, 2 for external webcam)
cap = cv2.VideoCapture(0)    

# if connecting to my iPhone, it takes a few seconds to connect after the first cap.read() call
connected = False
while not connected:
    connected = cap.read()[0]  # check if the webcam is opened successfully

# converts the input frame to a black and white thresholded image
def applyThreshold(frame):
    # convert the frame to grayscale
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

    # apply Gaussian blur to the grayscale image  
    blurred = cv2.GaussianBlur(gray, (BLUR_SIZE, BLUR_SIZE), 0)

    # apply binary thresholding to the blurred image
    ret, binary = cv2.threshold(blurred, THRESHOLD, MAX_VALUE, cv2.THRESH_BINARY_INV)

    return binary

# detects shapes based on counting corners of the contours
def shapeDetector(contour):
    # calculate the perimeter of the contour
    perimeter = cv2.arcLength(contour, True)

    # calculate the epsilon value for approximation
    epsilon = EPSILON_FACTOR * perimeter

    # approximate the contour to a polygon
    approx = cv2.approxPolyDP(contour, epsilon, True)

    # count corners of the approximated polygon
    corners = len(approx)

    # determine the shape based on the number of corners
    if corners < 3:
        shape = "Unknown"
    else:    
        if corners <= 7:
            shape = SHAPES[corners]
        else:
            shape = "Circle"

        # calculate the moments of the contour to find the centroid
        moments = cv2.moments(contour)
        if moments["m00"] != 0:
            # calculate the centroid of the contour
            cx = int(moments["m10"] / moments["m00"])
            cy = int(moments["m01"] / moments["m00"])

            # draw the centroid on the frame
            cv2.circle(frame, (cx, cy), CENTROID_POINT_RADIUS, CENTROID_COLOR, cv2.FILLED)

            # Display the shape name above the centroid
            cv2.putText(
                frame, 
                shape, 
                (cx + SHAPE_TEXT_OFFSET_X, cy + SHAPE_TEXT_OFFSET_Y), 
                cv2.FONT_HERSHEY_SIMPLEX, 
                SHAPE_TEXT_SIZE, 
                CENTROID_COLOR, 
                SHAPE_TEXT_STROKE_WIDTH)
    return shape

def applyContour(frame):
    # apply threshold to the frame
    binary = applyThreshold(frame)

    # find contours in the binary image
    contours, hierarchy = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    # loops through the detected contours, filters out small area contours
    for contour in contours:
        # calculate the area of the contour
        area = cv2.contourArea(contour)

        # filter out small contours based on area
        if area > CONTOUR_AREA_THRESHOLD:  
            # draw the contour on the original frame
            cv2.drawContours(frame, [contour], -1, CONTOUR_COLOR, CONTOUR_THICKNESS)

            # detect the shape of the contour
            shape = shapeDetector(contour)

            # add the shape to list of shapes on screen if it can be detected
            if shape != "Unknown": shapes_on_screen.append(shape)

    # prints the list of detected shapes to terminal if it has changed since the last frame
    global last_shapes_on_screen
    if shapes_on_screen != last_shapes_on_screen: print(shapes_on_screen)  
    last_shapes_on_screen = shapes_on_screen.copy()
    shapes_on_screen.clear()

# loops through the frames captured by the webcam
while True:
    # read a frame from the camera
    ret, frame = cap.read()         

    # error handling if the frame is not captured successfully
    if not ret:                             
        print("Failed to capture image")
        cap.release()
        exit()

    # apply contour detection to the captured frame
    applyContour(frame)

    # displays the captured frame                               
    cv2.imshow("Webcam", frame)

    # ends the program when the 'q' key is pressed
    if cv2.waitKey(1) & 0xFF == ord('q'):   
        break   

# releasing resources and closing windows at the end of the program
cap.release()                           
cv2.destroyAllWindows()                     


