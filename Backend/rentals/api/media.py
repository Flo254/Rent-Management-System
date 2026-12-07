import mimetypes

from django.http import FileResponse, Http404


def uploaded_image_response(image):
    if not image:
        raise Http404('Image is not available.')

    content_type, _ = mimetypes.guess_type(image.name)
    if not content_type or not content_type.startswith('image/'):
        raise Http404('Image is not available.')

    try:
        file_handle = image.open('rb')
    except (FileNotFoundError, OSError) as error:
        raise Http404('Image file is not available.') from error

    response = FileResponse(file_handle, content_type=content_type)
    response['X-Content-Type-Options'] = 'nosniff'
    return response
