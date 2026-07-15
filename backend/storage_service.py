import os
import shutil
import logging
import boto3
from abc import ABC, abstractmethod
from botocore.exceptions import ClientError

logger = logging.getLogger("StorageService")

class StorageProvider(ABC):
    @abstractmethod
    def upload_file(self, local_path: str, storage_path: str):
        pass

    @abstractmethod
    def download_file(self, storage_path: str, local_path: str):
        pass

    @abstractmethod
    def get_download_url(self, storage_path: str) -> str:
        pass


class LocalStorageProvider(StorageProvider):
    def __init__(self, bucket_dir: str = "media/buckets"):
        self.bucket_dir = os.path.abspath(bucket_dir)
        os.makedirs(self.bucket_dir, exist_ok=True)

    def _get_absolute_path(self, storage_path: str) -> str:
        # Strip any leading slashes/buckets to prevent escaping root
        cleaned = storage_path.lstrip("/")
        return os.path.abspath(os.path.join(self.bucket_dir, cleaned))

    def upload_file(self, local_path: str, storage_path: str):
        dest_path = self._get_absolute_path(storage_path)
        os.makedirs(os.path.dirname(dest_path), exist_ok=True)
        logger.info(f"LocalStorage: Uploading {local_path} -> {dest_path}")
        shutil.copy2(local_path, dest_path)

    def download_file(self, storage_path: str, local_path: str):
        src_path = self._get_absolute_path(storage_path)
        if not os.path.exists(src_path):
            raise FileNotFoundError(f"Storage file not found: {src_path}")
        os.makedirs(os.path.dirname(local_path), exist_ok=True)
        logger.info(f"LocalStorage: Downloading {src_path} -> {local_path}")
        shutil.copy2(src_path, local_path)

    def get_download_url(self, storage_path: str) -> str:
        return f"file:///{self._get_absolute_path(storage_path).replace(os.sep, '/')}"


class S3StorageProvider(StorageProvider):
    def __init__(self, bucket_name: str):
        self.bucket_name = bucket_name
        self.s3_client = boto3.client(
            "s3",
            aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
            endpoint_url=os.getenv("AWS_ENDPOINT_URL") # Useful for Supabase/MinIO
        )

    def upload_file(self, local_path: str, storage_path: str):
        cleaned = storage_path.lstrip("/")
        logger.info(f"S3Storage: Uploading {local_path} -> s3://{self.bucket_name}/{cleaned}")
        try:
            self.s3_client.upload_file(local_path, self.bucket_name, cleaned)
        except ClientError as e:
            logger.error(f"S3 upload failed: {e}")
            raise e

    def download_file(self, storage_path: str, local_path: str):
        cleaned = storage_path.lstrip("/")
        logger.info(f"S3Storage: Downloading s3://{self.bucket_name}/{cleaned} -> {local_path}")
        try:
            os.makedirs(os.path.dirname(local_path), exist_ok=True)
            self.s3_client.download_file(self.bucket_name, cleaned, local_path)
        except ClientError as e:
            logger.error(f"S3 download failed: {e}")
            raise e

    def get_download_url(self, storage_path: str) -> str:
        cleaned = storage_path.lstrip("/")
        try:
            url = self.s3_client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.bucket_name, "Key": cleaned},
                ExpiresIn=3600
            )
            return url
        except ClientError as e:
            logger.error(f"S3 presigned URL generation failed: {e}")
            raise e


def get_storage() -> StorageProvider:
    storage_type = os.getenv("STORAGE_TYPE", "local")
    if storage_type == "s3":
        bucket_name = os.getenv("S3_BUCKET_NAME", "ai-video-editor")
        return S3StorageProvider(bucket_name)
    else:
        bucket_dir = os.getenv("LOCAL_STORAGE_DIR", "media/buckets")
        return LocalStorageProvider(bucket_dir)
