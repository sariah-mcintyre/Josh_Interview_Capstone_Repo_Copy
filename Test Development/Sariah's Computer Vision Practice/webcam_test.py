import cv2
camera = cv2.VideoCapture(0)


while True:
    success, frame = camera.read()
    #print(frame.shape)
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray,(5,5),0)
    
    

    if not success:
        print("Could not access camera")
        break

    #cv2.imshow("My Webcam Gray", gray)

    edges_frame = cv2.Canny(blurred, 50, 150)

    contours, hierarchy = cv2.findContours(
    edges_frame,
    cv2.RETR_EXTERNAL,
    cv2.CHAIN_APPROX_SIMPLE
)
    for contour in contours:
        #print(f"original:{len(contour)}")
        epsilon = 0.02 * cv2.arcLength(contour, True)
        approx = cv2.approxPolyDP(contour,epsilon,True)
        area = cv2.contourArea(contour)
        if area < 5000:
            continue
        #print(f"approx:{len(approx)}")
        corners = len(approx)
        #print("Area:", area, "Corners:", corners)
        
        if corners == 3:
            print("Triangle")
        elif corners == 4:
            print("Square")
        elif corners == 6:
            print("Hexagon")
        #else:
            #print("No shape found")
    cv2.drawContours(frame, contours, -1, (0, 255, 0), 2)
   #print(len(contours))
   


    cv2.imshow("Edges Webcam", frame)
    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

camera.release()
cv2.destroyAllWindows()
