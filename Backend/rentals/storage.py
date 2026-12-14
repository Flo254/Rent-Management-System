import os
import cloudinary
import cloudinary.uploader
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible


@deconstructible
class DirectCloudinaryStorage(Storage):
    def __init__(self):
        cloudinary.config(
            cloud_name=os.getenv('CLOUDINARY_CLOUD_NAME', '').strip(),
            api_key=os.getenv('CLOUDINARY_API_KEY', '').strip(),
            api_secret=os.getenv('CLOUDINARY_API_SECRET', '').strip(),
            secure=True,
        )

    def _save(self, name, content):
        result = cloudinary.uploader.upload(
            content,
            folder='havenrent_properties',
            resource_type='image',
        )
        return result['secure_url']

    def url(self, name):
        if name and name.startswith(('http://', 'https://')):
            return name
        return cloudinary.CloudinaryImage(name).build_url(secure=True)

    def exists(self, name):
        return False

    def delete(self, name):
        pass
