
// =====================================================
// SOCKET.IO CONNECTION
// =====================================================

let socket = null;

if (typeof window.io === "function") {
    socket = window.io();

    socket.on("connect", function () {
        console.log("Socket.IO Connected:", socket.id);
    });

    socket.on("disconnect", function () {
        console.log("Socket.IO Disconnected");
    });

    socket.on("connect_error", function (error) {
        console.error("Socket Connection Error:", error);
    });

    // Receive drawing from other users
    socket.on("draw_update", function (data) {
        if (!data || data.sender === socket.id) return;
        handleRemoteDrawing(data);
    });

    socket.on("clear_board", function (data) {
        if (data && data.sender === socket.id) return;
        fillWhiteBackground();
        saveState(false);
    });

} else {
    console.error("Socket.IO library not loaded!");
}

// =====================================================
// CANVAS
// =====================================================

const canvas = document.getElementById("canvas");

if (!canvas) {
    throw new Error("Canvas element not found!");
}

const ctx = canvas.getContext("2d");

canvas.width = 1100;
canvas.height = 550;

// =====================================================
// VARIABLES
// =====================================================

let tool = "pencil";
let drawing = false;

let startX = 0;
let startY = 0;

let color = "#000000";
let brush = 3;

let history = [];
let redoHistory = [];

let currentStroke = [];
let strokeStartState = null;
let shapePreviewState = null;

let isRemoteDrawing = false;

// =====================================================
// BACKGROUND
// =====================================================

function fillWhiteBackground() {
    ctx.save();
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.restore();
}

// =====================================================
// HISTORY
// =====================================================

function saveState(clearRedo = true) {

    history.push(canvas.toDataURL("image/png"));

    if (history.length > 30) {
        history.shift();
    }

    if (clearRedo) {
        redoHistory = [];
    }
}

function restoreImage(data, callback) {

    if (!data) return;

    const img = new Image();

    img.onload = function () {

        ctx.clearRect(0, 0, canvas.width, canvas.height);

        ctx.drawImage(
            img,
            0,
            0,
            canvas.width,
            canvas.height
        );

        if (callback) callback();
    };

    img.onerror = function () {
        console.error("Unable to restore canvas image.");
    };

    img.src = data;
}

// =====================================================
// TOOL SELECTION
// =====================================================

const toolButtons = document.querySelectorAll(".tool");

function selectTool(selectedTool) {

    tool = selectedTool;

    toolButtons.forEach(function (button) {
        button.classList.remove("active");
    });

    const selectedButton = document.getElementById(selectedTool);

    if (selectedButton) {
        selectedButton.classList.add("active");
    }
}

[
    "pencil",
    "eraser",
    "line",
    "rectangle",
    "circle",
    "text"
].forEach(function (name) {

    const button = document.getElementById(name);

    if (button) {
        button.onclick = function () {
            selectTool(name);
        };
    }
});

// =====================================================
// COLOR
// =====================================================

const colorPicker = document.getElementById("colorPicker");

if (colorPicker) {
    colorPicker.oninput = function () {
        color = this.value;
    };
}

// =====================================================
// BRUSH SIZE
// =====================================================

const brushSize = document.getElementById("brushSize");

if (brushSize) {
    brushSize.oninput = function () {
        brush = Number(this.value);
    };
}

// =====================================================
// CANVAS POSITION
// =====================================================

function getCanvasPosition(event) {

    const rect = canvas.getBoundingClientRect();

    return {
        x: (event.clientX - rect.left) *
            canvas.width / rect.width,

        y: (event.clientY - rect.top) *
            canvas.height / rect.height
    };
}

// =====================================================
// BROADCAST DRAWING
// =====================================================

function broadcastDrawing(data) {

    if (!socket || !socket.connected || isRemoteDrawing) {
        return;
    }

    socket.emit("draw_update", {
        ...data,
        sender: socket.id
    });
}

// =====================================================
// REMOTE DRAWING
// =====================================================

function handleRemoteDrawing(data) {

    if (!data) return;

    isRemoteDrawing = true;

    try {

        ctx.save();

        ctx.strokeStyle = data.tool === "eraser"
            ? "#ffffff"
            : (data.color || "#000000");

        ctx.lineWidth = data.tool === "eraser"
            ? Math.max(4, (data.brush || 3) * 4)
            : (data.brush || 3);

        ctx.lineCap = "round";
        ctx.lineJoin = "round";

        if (data.type === "stroke" && Array.isArray(data.points)) {

            if (data.points.length > 0) {

                ctx.beginPath();

                ctx.moveTo(
                    data.points[0].x,
                    data.points[0].y
                );

                data.points.forEach(function (point) {
                    ctx.lineTo(point.x, point.y);
                });

                ctx.stroke();
            }
        }

        else if (data.type === "shape") {

            const { x1, y1, x2, y2 } = data;

            ctx.strokeStyle = data.color || "#000000";
            ctx.lineWidth = data.brush || 3;

            if (data.tool === "line") {

                ctx.beginPath();
                ctx.moveTo(x1, y1);
                ctx.lineTo(x2, y2);
                ctx.stroke();
            }

            else if (data.tool === "rectangle") {

                ctx.strokeRect(
                    x1,
                    y1,
                    x2 - x1,
                    y2 - y1
                );
            }

            else if (data.tool === "circle") {

                const radius = Math.sqrt(
                    Math.pow(x2 - x1, 2) +
                    Math.pow(y2 - y1, 2)
                );

                ctx.beginPath();
                ctx.arc(x1, y1, radius, 0, Math.PI * 2);
                ctx.stroke();
            }
        }

        else if (data.type === "text") {

            ctx.fillStyle = data.color || "#000000";
            ctx.font = data.font || "18px Arial";
            ctx.fillText(data.text, data.x, data.y);
        }

        ctx.restore();

    } finally {
        isRemoteDrawing = false;
    }
}

// =====================================================
// POINTER DOWN
// =====================================================

function startDrawing(event) {

    if (event.button !== undefined && event.button !== 0) {
        return;
    }

    if (event.cancelable) event.preventDefault();

    const position = getCanvasPosition(event);

    startX = position.x;
    startY = position.y;

    // TEXT TOOL

    if (tool === "text") {

        const text = prompt("Enter Text:");

        if (text && text.trim()) {

            saveState();

            const font = `${Math.max(14, brush * 6)}px Arial`;

            ctx.fillStyle = color;
            ctx.font = font;
            ctx.textBaseline = "alphabetic";

            ctx.fillText(text.trim(), startX, startY);

            broadcastDrawing({
                type: "text",
                text: text.trim(),
                x: startX,
                y: startY,
                color: color,
                font: font
            });

            saveState();
        }

        return;
    }

    drawing = true;

    currentStroke = [];

    strokeStartState = canvas.toDataURL("image/png");

    shapePreviewState = strokeStartState;

    currentStroke.push({
        x: startX,
        y: startY
    });

    if (canvas.setPointerCapture && event.pointerId !== undefined) {
        canvas.setPointerCapture(event.pointerId);
    }

    if (tool === "pencil" || tool === "eraser") {

        ctx.beginPath();
        ctx.moveTo(startX, startY);

        ctx.strokeStyle = tool === "eraser" ? "#ffffff" : color;

        ctx.lineWidth = tool === "eraser"
            ? Math.max(4, brush * 4)
            : brush;

        ctx.lineCap = "round";
        ctx.lineJoin = "round";
    }
}

// =====================================================
// POINTER MOVE
// =====================================================

function moveDrawing(event) {

    if (!drawing) return;

    if (event.cancelable) event.preventDefault();

    const position = getCanvasPosition(event);

    const currentX = position.x;
    const currentY = position.y;

    if (tool === "pencil" || tool === "eraser") {

        ctx.strokeStyle = tool === "eraser" ? "#ffffff" : color;

        ctx.lineWidth = tool === "eraser"
            ? Math.max(4, brush * 4)
            : brush;

        ctx.lineCap = "round";
        ctx.lineJoin = "round";

        ctx.lineTo(currentX, currentY);
        ctx.stroke();

        currentStroke.push({
            x: currentX,
            y: currentY
        });
    }
}

// =====================================================
// POINTER UP
// =====================================================

function finishDrawing(event) {

    if (!drawing) return;

    const position = getCanvasPosition(event);

    const endX = position.x;
    const endY = position.y;

    drawing = false;

    if (tool === "pencil" || tool === "eraser") {

        ctx.closePath();

        if (currentStroke.length > 1) {

            saveState();

            broadcastDrawing({
                type: "stroke",
                tool: tool,
                points: currentStroke,
                color: color,
                brush: brush
            });
        }

        return;
    }

    ctx.strokeStyle = color;
    ctx.lineWidth = brush;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";

    if (tool === "line") {

        ctx.beginPath();
        ctx.moveTo(startX, startY);
        ctx.lineTo(endX, endY);
        ctx.stroke();
        ctx.closePath();
    }

    else if (tool === "rectangle") {

        ctx.strokeRect(
            startX,
            startY,
            endX - startX,
            endY - startY
        );
    }

    else if (tool === "circle") {

        const radius = Math.sqrt(
            Math.pow(endX - startX, 2) +
            Math.pow(endY - startY, 2)
        );

        ctx.beginPath();
        ctx.arc(startX, startY, radius, 0, Math.PI * 2);
        ctx.stroke();
        ctx.closePath();
    }

    broadcastDrawing({
        type: "shape",
        tool: tool,
        x1: startX,
        y1: startY,
        x2: endX,
        y2: endY,
        color: color,
        brush: brush
    });

    saveState();
}

// =====================================================
// POINTER EVENTS
// =====================================================

canvas.addEventListener("pointerdown", startDrawing);

canvas.addEventListener("pointermove", moveDrawing);

canvas.addEventListener("pointerup", finishDrawing);

canvas.addEventListener("pointercancel", finishDrawing);

// =====================================================
// UNDO
// =====================================================

const undoButton = document.getElementById("undo");

if (undoButton) {

    undoButton.onclick = function () {

        if (history.length <= 1) return;

        const currentState = history.pop();

        redoHistory.push(currentState);

        restoreImage(history[history.length - 1]);
    };
}

// =====================================================
// REDO
// =====================================================

const redoButton = document.getElementById("redo");

if (redoButton) {

    redoButton.onclick = function () {

        if (redoHistory.length === 0) return;

        const state = redoHistory.pop();

        history.push(state);

        restoreImage(state);
    };
}

// =====================================================
// CLEAR
// =====================================================

const clearButton = document.getElementById("clear");

if (clearButton) {

    clearButton.onclick = function () {

        if (!confirm("Clear Whiteboard?")) return;

        fillWhiteBackground();

        saveState();

        if (socket && socket.connected) {
            socket.emit("clear_board", {
                sender: socket.id
            });
        }
    };
}

// =====================================================
// SAVE PNG
// =====================================================

const saveButton = document.getElementById("save");

if (saveButton) {

    saveButton.onclick = function () {

        const link = document.createElement("a");

        link.download = "whiteboard.png";

        link.href = canvas.toDataURL("image/png");

        document.body.appendChild(link);

        link.click();

        document.body.removeChild(link);
    };
}

// =====================================================
// DISTANCE
// =====================================================

function distance(a, b) {

    return Math.sqrt(
        Math.pow(b.x - a.x, 2) +
        Math.pow(b.y - a.y, 2)
    );
}

// =====================================================
// PATH LENGTH
// =====================================================

function pathLength(points) {

    let total = 0;

    for (let i = 1; i < points.length; i++) {
        total += distance(points[i - 1], points[i]);
    }

    return total;
}

// =====================================================
// ANGLE
// =====================================================

function getAngle(a, b, c) {

    const abx = a.x - b.x;
    const aby = a.y - b.y;

    const cbx = c.x - b.x;
    const cby = c.y - b.y;

    const dot = abx * cbx + aby * cby;

    const mag1 = Math.sqrt(abx * abx + aby * aby);
    const mag2 = Math.sqrt(cbx * cbx + cby * cby);

    if (mag1 === 0 || mag2 === 0) return 180;

    let value = dot / (mag1 * mag2);

    value = Math.max(-1, Math.min(1, value));

    return Math.acos(value) * 180 / Math.PI;
}

// =====================================================
// CORNER DETECTION
// =====================================================

function detectCorners(points) {

    const corners = [];

    const windowSize = 8;

    if (points.length < windowSize * 2 + 1) {
        return corners;
    }

    for (
        let i = windowSize;
        i < points.length - windowSize;
        i++
    ) {

        const angle = getAngle(
            points[i - windowSize],
            points[i],
            points[i + windowSize]
        );

        if (angle < 125) {

            if (
                corners.length === 0 ||
                distance(
                    corners[corners.length - 1],
                    points[i]
                ) > 35
            ) {
                corners.push(points[i]);
            }
        }
    }

    return corners;
}

// =====================================================
// CIRCULARITY
// =====================================================

function circularity(points, centerX, centerY) {

    if (points.length === 0) return 0;

    const radii = points.map(function (point) {

        return Math.sqrt(
            Math.pow(point.x - centerX, 2) +
            Math.pow(point.y - centerY, 2)
        );
    });

    const average = radii.reduce((a, b) => a + b, 0)
        / radii.length;

    if (average === 0) return 0;

    const deviation = radii.reduce(function (total, radius) {

        return total + Math.abs(radius - average);

    }, 0) / radii.length;

    return Math.max(0, 1 - deviation / average);
}

// =====================================================
// DRAW SQUARE
// =====================================================

function drawSquare(minX, minY, maxX, maxY) {

    const size = Math.min(maxX - minX, maxY - minY);

    const centerX = (minX + maxX) / 2;
    const centerY = (minY + maxY) / 2;

    ctx.strokeStyle = color;
    ctx.lineWidth = brush;

    ctx.strokeRect(
        centerX - size / 2,
        centerY - size / 2,
        size,
        size
    );
}

// =====================================================
// DRAW CIRCLE
// =====================================================

function drawRecognizedCircle(minX, minY, maxX, maxY) {

    const centerX = (minX + maxX) / 2;
    const centerY = (minY + maxY) / 2;

    const radius = Math.min(maxX - minX, maxY - minY) / 2;

    ctx.strokeStyle = color;
    ctx.lineWidth = brush;

    ctx.beginPath();
    ctx.arc(centerX, centerY, radius, 0, Math.PI * 2);
    ctx.stroke();
    ctx.closePath();
}

// =====================================================
// DRAW TRIANGLE
// =====================================================

function drawRecognizedTriangle(points) {

    if (points.length !== 3) return;

    ctx.strokeStyle = color;
    ctx.lineWidth = brush;

    ctx.beginPath();

    ctx.moveTo(points[0].x, points[0].y);
    ctx.lineTo(points[1].x, points[1].y);
    ctx.lineTo(points[2].x, points[2].y);

    ctx.closePath();
    ctx.stroke();
}

// =====================================================
// TRIANGLE POINTS
// =====================================================

function getTrianglePoints(points, corners) {

    const result = [points[0]];

    for (let i = 0; i < corners.length; i++) {

        const candidate = corners[i];

        let farEnough = true;

        for (let j = 0; j < result.length; j++) {

            if (distance(candidate, result[j]) < 40) {
                farEnough = false;
                break;
            }
        }

        if (farEnough) {
            result.push(candidate);
        }

        if (result.length === 3) break;
    }

    return result;
}

// =====================================================
// AI RECOGNITION
// =====================================================

function recognizeSketch() {

    if (!currentStroke || currentStroke.length < 15) {

        alert("Please draw a bigger shape first.");
        return;
    }

    const points = currentStroke.slice();

    let minX = Infinity;
    let maxX = -Infinity;

    let minY = Infinity;
    let maxY = -Infinity;

    points.forEach(function (point) {

        minX = Math.min(minX, point.x);
        maxX = Math.max(maxX, point.x);

        minY = Math.min(minY, point.y);
        maxY = Math.max(maxY, point.y);
    });

    const width = maxX - minX;
    const height = maxY - minY;

    if (width < 50 || height < 50) {

        alert("Please draw a bigger shape.");
        return;
    }

    const first = points[0];
    const last = points[points.length - 1];

    const closeDistance = distance(first, last);

    const diagonal = Math.sqrt(width * width + height * height);

    const closed = closeDistance < diagonal * 0.25;

    const total = pathLength(points);

    const direct = distance(first, last);

    const straightness = total > 0 ? direct / total : 0;

    const originalColor = color;
    const originalBrush = brush;

    // LINE

    if (!closed && straightness > 0.85) {

        restoreImage(strokeStartState, function () {

            ctx.strokeStyle = originalColor;
            ctx.lineWidth = originalBrush;

            ctx.beginPath();
            ctx.moveTo(first.x, first.y);
            ctx.lineTo(last.x, last.y);
            ctx.stroke();
            ctx.closePath();

            saveState();

            alert("AI Recognized: Line");
        });

        return;
    }

    if (!closed) {

        alert("Please close the shape properly.");
        return;
    }

    const corners = detectCorners(points);

    const ratio = width / height;

    const centerX = (minX + maxX) / 2;
    const centerY = (minY + maxY) / 2;

    const circleScore = circularity(
        points,
        centerX,
        centerY
    );

    const almostSquare = ratio > 0.75 && ratio < 1.25;

    // SQUARE

    if (corners.length >= 3 && almostSquare) {

        restoreImage(strokeStartState, function () {

            color = originalColor;
            brush = originalBrush;

            drawSquare(minX, minY, maxX, maxY);

            saveState();

            alert("AI Recognized: Square");
        });

        return;
    }

    // RECTANGLE

    if (corners.length >= 3) {

        restoreImage(strokeStartState, function () {

            ctx.strokeStyle = originalColor;
            ctx.lineWidth = originalBrush;

            ctx.strokeRect(minX, minY, width, height);

            saveState();

            alert("AI Recognized: Rectangle");
        });

        return;
    }

    // CIRCLE

    if (
        ratio > 0.70 &&
        ratio < 1.30 &&
        circleScore >= 0.78
    ) {

        restoreImage(strokeStartState, function () {

            color = originalColor;
            brush = originalBrush;

            drawRecognizedCircle(minX, minY, maxX, maxY);

            saveState();

            alert("AI Recognized: Circle");
        });

        return;
    }

    // TRIANGLE

    if (
        corners.length >= 2 &&
        corners.length <= 4 &&
        circleScore < 0.78
    ) {

        const trianglePoints = getTrianglePoints(
            points,
            corners
        );

        if (trianglePoints.length === 3) {

            restoreImage(strokeStartState, function () {

                color = originalColor;
                brush = originalBrush;

                drawRecognizedTriangle(trianglePoints);

                saveState();

                alert("AI Recognized: Triangle");
            });

            return;
        }
    }

    alert("AI could not recognize the sketch.");
}

// =====================================================
// AI BUTTON
// =====================================================

const aiButton = document.getElementById("aiRecognize");

if (aiButton) {

    aiButton.onclick = function () {
        recognizeSketch();
    };
}

// =====================================================
// INITIALIZE
// =====================================================

fillWhiteBackground();

history = [];
redoHistory = [];

saveState();

selectTool("pencil");

console.log("Collaborative Whiteboard loaded successfully!");
