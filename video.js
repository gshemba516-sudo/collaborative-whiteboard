let stream;

async function startVideo()
{
    try
    {
        stream = await navigator.mediaDevices.getUserMedia({
            video:true,
            audio:true
        });

        document.getElementById("video").srcObject = stream;
    }

    catch(error)
    {
        alert("Camera Access Denied");
    }
}

function stopVideo()
{
    if(stream)
    {
        stream.getTracks().forEach(track => track.stop());
    }

    document.getElementById("video").srcObject = null;
}