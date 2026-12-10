#!/usr/bin/env python3

import cv2
from pathlib import Path
import numpy as np
from itertools import combinations

################################## HELPER FUNCTIONS ################################################

def get_rectangle_corners(rectangle, fitted_lines):
    pair1, pair2 = rectangle

    corners = []

    for i in pair1:
        for j in pair2:
            point = line_intersection(
                fitted_lines[i],
                fitted_lines[j]
            )

            if point is not None:
                corners.append(point)

    # Sort corners by their angle around the rectangle's center
    center = np.mean(corners, axis=0)

    corners.sort(
        key=lambda point: np.arctan2(
            point[1] - center[1],
            point[0] - center[0]
        )
    )

    return np.array(corners, dtype=np.int32)

def find_rectangles(fitted_lines, parallel_tolerance=5,
                    perpendicular_tolerance=5):

    rectangles = []

    for group in combinations(range(len(fitted_lines)), 4):

        a, b, c, d = group

        # Test the three possible pairings
        pairings = [
            ((a, b), (c, d)),
            ((a, c), (b, d)),
            ((a, d), (b, c))
        ]

        for pair1, pair2 in pairings:

            line1 = fitted_lines[pair1[0]]
            line2 = fitted_lines[pair1[1]]
            line3 = fitted_lines[pair2[0]]
            line4 = fitted_lines[pair2[1]]

            angle1 = line_angle(line1)
            angle2 = line_angle(line2)
            angle3 = line_angle(line3)
            angle4 = line_angle(line4)

            # Opposite sides should be parallel
            if angle_difference(angle1, angle2) > parallel_tolerance:
                continue

            if angle_difference(angle3, angle4) > parallel_tolerance:
                continue

            # The two orientations should be perpendicular
            if abs(angle_difference(angle1, angle3) - 90) > perpendicular_tolerance:
                continue

            rectangles.append((pair1, pair2))

    return rectangles

def line_angle(line):
    vx, vy, x, y = line

    return np.degrees(np.arctan2(vy, vx)) % 180


def angle_difference(a1, a2):
    difference = abs(a1 - a2)
    return min(difference, 180 - difference)


def line_intersection(line1, line2):
    vx1, vy1, x1, y1 = line1
    vx2, vy2, x2, y2 = line2

    A = np.array([
        [vx1, -vx2],
        [vy1, -vy2]
    ])

    b = np.array([x2-x1, y2-y1])

    if abs(np.linalg.det(A)) < 1e-6:
        return None

    t, s = np.linalg.solve(A, b)

    intersection = (
        x1 + t * vx1,
        y1 + t * vy1
    )

    return intersection




def fit_group(group):
    points = []

    for line in group:
        x1, y1, x2, y2 = line.flatten()
        points.append([x1, y1])
        points.append([x2, y2])

    points = np.array(points, dtype=np.float32)

    vx, vy, x, y = cv2.fitLine(
        points,
        cv2.DIST_L2,
        0,
        0.01,
        0.01
    ).flatten()

    return vx, vy, x, y

def angle(a,b,c):
    ba = a-b
    bc = c-b
    cosine = np.dot(ba, bc) / (
        np.linalg.norm(ba) * np.linalg.norm(bc)
    )

    cosine = np.clip(cosine, -1.0, 1.0)

    return np.degrees(np.arccos(cosine))

def same_line(line1, line2, angle_tolerance=4, distance_tolerance=5):
    x1, y1, x2, y2 = line1.flatten()
    a1, b1, a2, b2 = line2.flatten()

    # Direction vectors
    dx1, dy1 = x2 - x1, y2 - y1
    dx2, dy2 = a2 - a1, b2 - b1

    # Normalize angles to compare orientations (0 to 180 degrees)
    angle1 = np.degrees(np.arctan2(dy1, dx1)) % 180
    angle2 = np.degrees(np.arctan2(dy2, dx2)) % 180

    angle_difference = abs(angle1 - angle2)
    angle_difference = min(angle_difference, 180 - angle_difference)

    if angle_difference > angle_tolerance:
        return False

    # Midpoint of each segment
    midpoint1 = np.array([(x1+x2)/2, (y1+y2)/2])
    midpoint2 = np.array([(a1+a2)/2, (b1+b2)/2])

    # Perpendicular distance from midpoint2 to line1
    length = np.hypot(dx1, dy1)
    distance = abs(
        dx1 * (y1 - midpoint2[1]) -
        dy1 * (x1 - midpoint2[0])
    ) / length

    return distance <= distance_tolerance


#################################################################################################################

image_folder = Path("bil_images")

image_paths = sorted([
    p for p in image_folder.iterdir()
    if p.suffix.lower() in [".png", ".jpg", ".jpeg", ".bmp"]
])

print(f"Found {len(image_paths)} images")

for path in image_paths [:2]: #[:3]
    image = cv2.imread(str(path))

    #get resolutions (recall these are not all the same, may be a problem in the future)
    if image is None:
        continue
    height,width,channels = image.shape
    print(f"{path.name}: {width} by {height}")

    #Detection
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (11,11),0)
    edges = cv2.Canny(blurred, 50,100)

    lines = cv2.HoughLinesP(
        edges,
        rho=1,
        theta=np.pi/180,
        threshold=25,
        minLineLength=25,
        maxLineGap=10
    )
    line_image = image.copy()

    if lines is not None:

        # Group all detected lines
        line_groups = []

        for line in lines:
            added = False

            for group in line_groups:
                if any(same_line(line, existing) for existing in group):
                    group.append(line)
                    added = True
                    break

            if not added:
                line_groups.append([line])

        print("Number of line groups:", len(line_groups))

        # Fit one infinite line per group
        fitted_lines = [
            fit_group(group) for group in line_groups
        ]
        rectangles = find_rectangles(fitted_lines)
        for rectangle in rectangles:
            corners = get_rectangle_corners(rectangle, fitted_lines)

            for point in corners:
                x, y = point

                cv2.circle(
                    line_image,
                    (int(x), int(y)),
                    7,
                    (0, 0, 255),
                    -1
                )
        for rectangle in rectangles:
            corners = get_rectangle_corners(rectangle, fitted_lines)
            print(rectangle, corners)

        print("Rectangle candidates:", rectangles)
        

        #draw all fitted lines
        line_image = image.copy()
        for rectangle in rectangles:
            corners = get_rectangle_corners(rectangle, fitted_lines)

            cv2.polylines(
                line_image,
                [corners],
                isClosed=True,
                color=(0, 255, 255),
                thickness=3
            )

        for vx, vy, x, y in fitted_lines:
            length = 2000

            pt1 = (
                int(x - vx * length),
                int(y - vy * length)
            )

            pt2 = (
                int(x + vx * length),
                int(y + vy * length)
            )

            cv2.line(line_image, pt1, pt2, (0, 255, 0), 2)

        # Calculate all intersections
        intersections = []

        for i in range(len(fitted_lines)):
            for j in range(i+1, len(fitted_lines)):
                point = line_intersection(
                    fitted_lines[i],
                    fitted_lines[j]
                )

                if point is not None:
                    intersections.append(point)

        print("Number of intersections:", len(intersections))

        # Draw intersections
        for point in intersections:
            x, y = point

            cv2.circle(
                line_image,
                (int(x), int(y)),
                6,
                (0, 0, 255),
                -1
            )

        for rectangle in rectangles:
            corners = get_rectangle_corners(rectangle, fitted_lines)

            cv2.polylines(
                line_image,
                [corners],
                isClosed=True,
                color=(0, 255, 255),
                thickness=3
            )

        # Display
        cv2.imshow("Original", image)
        cv2.waitKey(0)
        cv2.destroyAllWindows()

        cv2.imshow("Grayscale", gray)
        cv2.waitKey(0)
        cv2.destroyAllWindows()

        cv2.imshow("Gaussian", blurred)
        cv2.waitKey(0)
        cv2.destroyAllWindows()

        cv2.imshow("Intersections", edges)
        cv2.waitKey(0)
        cv2.destroyAllWindows()



        cv2.imshow("Intersections", line_image)
        cv2.waitKey(0)
        cv2.destroyAllWindows()
        # # Display everything together
        # cv2.imshow("edges", edges)
        # cv2.waitKey(0)
        # cv2.destroyAllWindows()
            

      

        # # Now visualize the completed groups
        # line_image = image.copy()

        # for line in line_group_1:
        #     x1, y1, x2, y2 = line.flatten()
        #     cv2.line(
        #         line_image,
        #         (int(x1), int(y1)),
        #         (int(x2), int(y2)),
        #         (0, 255, 0),
        #         2
        #     )

        # for group_name, group in [
        #     ("Group 1", line_group_1),
        #     ("Group 2", line_group_2)
        # ]:
        #     print(group_name)

        #     for line in group:
        #         x1, y1, x2, y2 = line.flatten()
        #         angle = np.degrees(np.arctan2(y2-y1, x2-x1))
        #         length = np.hypot(x2-x1, y2-y1)

        #         print(
        #             f"  Angle: {angle:.1f}, "
        #             f"Length: {length:.1f}, "
        #             f"Start: ({x1}, {y1}), "
        #             f"End: ({x2}, {y2})"
        #         )

        # for line in line_group_2:
        #     x1, y1, x2, y2 = line.flatten()
        #     cv2.line(
        #         line_image,
        #         (int(x1), int(y1)),
        #         (int(x2), int(y2)),
        #         (255, 0, 0),
        #         2
        #     )

        # print("Group 1:", len(line_group_1))
        # print("Group 2:", len(line_group_2))

        # cv2.imshow("Grouped Lines", line_image)
        # cv2.waitKey(0)
        # cv2.destroyAllWindows()


    



    # print("Group 1:", len(line_group_1))
    # print("Group 2:", len(line_group_2))
    # cv2.imshow("Edges", edges)
    # cv2.imshow("Detected Lines", line_image)
    # cv2.waitKey(0)
    # cv2.destroyAllWindows()




    # #Uncomment for Canny images
    # cv2.imshow("Edges", edges)
    # cv2.waitKey(0)

    # contours, _ = cv2.findContours(
    #     edges,
    #     cv2.RETR_LIST,
    #     cv2.CHAIN_APPROX_SIMPLE
    # )
    # contour_image = image.copy()

    # cv2.drawContours(
    #     contour_image,
    #     contours,
    #     -1,
    #     (0,255,0),
    #     2
    # )
    # #Uncomment for Contours -- in color
    # cv2.imshow("Contours", contour_image)
    # cv2.waitKey(0)

    # for contour in contours:
    #     perimeter = cv2.arcLength(contour, True)

    #     for epsilon_factor in [0.005, 0.01, 0.02, 0.04]:
    #         approx = cv2.approxPolyDP(
    #             contour,
    #             epsilon_factor * perimeter,
    #             True
    #         )

    #         points = approx.reshape(-1, 2)
    #         unique_points = np.unique(points, axis=0)

    #         if len(points) == 4 or len(unique_points) >= 3:
    #             print(
    #                 f"Epsilon: {epsilon_factor}, "
    #                 f"Points: {len(points)}, "
    #                 f"Unique: {len(unique_points)}, "
    #                 f"Area: {cv2.contourArea(contour):.1f}"
    #             )
    #             print(points)

    # cv2.imshow("Quadrilaterals", image)
    # cv2.waitKey(0)
    # cv2.destroyAllWindows()

    # total_contours = len(contours)
    # four_points = 0
    # convex = 0
    # size_ok = 0
    # area_ok = 0
    # angle_ok = 0


    # for contour in contours:
    #     perimeter = cv2.arcLength(contour, True)
    #     approx = cv2.approxPolyDP(contour, 0.02*perimeter, True)

    #     if len(approx) != 4:
    #         continue
    #     four_points += 1

    #     if not cv2.isContourConvex(approx):
    #         continue
    #     convex += 1

    #     points = approx.reshape(4,2)

    #     sides = [
    #         np.linalg.norm(points[(i+1)%4] - points[i])
    #         for i in range(4)
    #     ]

    #     #if min(sides) < 10:
    #         #continue
    #     #size_ok += 1
    #     print("Side lengths:", sides)

    #     if cv2.contourArea(approx) < 100:
    #         continue
    #     area_ok += 1

    #     angles = [
    #         angle(points[(i-1)%4], points[i], points[(i+1)%4])
    #         for i in range(4)
    #     ]

    #     if not all(65 <= a <= 115 for a in angles):
    #         continue
    #     angle_ok += 1

    #     cv2.drawContours(image, [approx], -1, (0,255,0), 3)

    # print(f"Contours: {total_contours}")
    # print(f"Four points: {four_points}")
    # print(f"Convex: {convex}")
    # print(f"Size OK: {size_ok}")
    # print(f"Area OK: {area_ok}")
    # print(f"Angles OK: {angle_ok}")

    # cv2.imshow("Detected Squares", image)
    # cv2.waitKey(0)
    

    




