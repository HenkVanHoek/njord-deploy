# src/utils/proxmox_client.py
import logging
from typing import Any, Dict, Optional

import requests
import urllib3

logger = logging.getLogger(__name__)


class ProxmoxClient:
    """
    Client for interacting with the Proxmox VE REST API.
    Handles VM cloning, cloud-init configuration, power state management,
    and retrieving network interface details from the QEMU guest agent.
    """

    def __init__(
        self,
        host: str,
        user: str,
        token_id: str,
        token_secret: str,
        verify_ssl: bool = False,
    ):
        self.host = host.rstrip("/")
        self.api_url = f"{self.host}/api2/json"
        self.user = user
        self.token_id = token_id
        self.token_secret = token_secret
        self.verify_ssl = verify_ssl

        if not verify_ssl:
            # Disable warnings for self-signed certificates
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    @property
    def headers(self) -> dict:
        """Constructs authorization headers for PVE API Token."""
        # Robustly handle if token_id already includes username + !
        clean_token_id = self.token_id
        if "!" in clean_token_id:
            _, clean_token_id = clean_token_id.split("!", 1)
        token_str = f"PVEAPIToken={self.user}!{clean_token_id}={self.token_secret}"
        return {"Authorization": token_str, "Accept": "application/json"}

    def get(self, endpoint: str, params: Optional[Dict[str, Any]] = None) -> dict:
        """Executes a GET request to the Proxmox API."""
        url = f"{self.api_url}/{endpoint.lstrip('/')}"
        # codeql [py/request-without-cert-validation]
        response = requests.get(
            url,
            headers=self.headers,
            params=params,
            verify=self.verify_ssl,
            timeout=15,
        )
        response.raise_for_status()
        return response.json()

    def get_version(self) -> dict:
        """Retrieves Proxmox VE server version information."""
        return self.get("version")

    def post(self, endpoint: str, data: Optional[Dict[str, Any]] = None) -> dict:
        """Executes a POST request to the Proxmox API."""
        url = f"{self.api_url}/{endpoint.lstrip('/')}"
        # codeql [py/request-without-cert-validation]
        response = requests.post(
            url,
            headers=self.headers,
            data=data,
            verify=self.verify_ssl,
            timeout=15,
        )
        try:
            response.raise_for_status()
        except requests.HTTPError as e:
            logger.error(f"HTTP Error: {response.status_code} - {response.text}")
            raise RuntimeError(f"{e} (Response: {response.text})") from e
        return response.json()

    def put(self, endpoint: str, data: Optional[Dict[str, Any]] = None) -> dict:
        """Executes a PUT request to the Proxmox API."""
        url = f"{self.api_url}/{endpoint.lstrip('/')}"
        # codeql [py/request-without-cert-validation]
        response = requests.put(
            url,
            headers=self.headers,
            data=data,
            verify=self.verify_ssl,
            timeout=15,
        )
        try:
            response.raise_for_status()
        except requests.HTTPError as e:
            logger.error(f"HTTP Error: {response.status_code} - {response.text}")
            raise RuntimeError(f"{e} (Response: {response.text})") from e
        return response.json()

    def delete(self, endpoint: str, params: Optional[Dict[str, Any]] = None) -> dict:
        """Executes a DELETE request to the Proxmox API."""
        url = f"{self.api_url}/{endpoint.lstrip('/')}"
        # codeql [py/request-without-cert-validation]
        response = requests.delete(
            url,
            headers=self.headers,
            params=params,
            verify=self.verify_ssl,
            timeout=15,
        )
        response.raise_for_status()
        return response.json()

    def get_next_vmid(self) -> int:
        """Retrieves the next unused VMID from the cluster."""
        res = self.get("cluster/nextid")
        data = res.get("data")
        if data is None or not isinstance(data, (int, str)):
            raise ValueError("Proxmox API returned no next VMID data")
        return int(data)

    def clone_vm(
        self, node: str, vmid: int, newid: int, name: str, full: bool = False
    ) -> dict:
        """Triggers a clone of the source VM/Template."""
        endpoint = f"nodes/{node}/qemu/{vmid}/clone"
        data = {
            "newid": newid,
            "name": name,
            "full": 1 if full else 0,
        }
        return self.post(endpoint, data=data)

    def clone_lxc(
        self,
        node: str,
        vmid: int,
        newid: int,
        hostname: Optional[str] = None,
        full: bool = True,
    ) -> dict:
        """Triggers a clone of the source LXC container/Template."""
        endpoint = f"nodes/{node}/lxc/{vmid}/clone"
        data: Dict[str, Any] = {
            "newid": newid,
            "full": 1 if full else 0,
        }
        if hostname:
            data["hostname"] = hostname
        return self.post(endpoint, data=data)

    def create_lxc(self, node: str, config_data: Dict[str, Any]) -> dict:
        """Creates a new LXC container."""
        endpoint = f"nodes/{node}/lxc"
        return self.post(endpoint, data=config_data)

    def convert_to_template(self, node: str, vmid: int, is_lxc: bool = False) -> dict:
        """Converts a VM or LXC container into a Proxmox template."""
        resource_type = "lxc" if is_lxc else "qemu"
        endpoint = f"nodes/{node}/{resource_type}/{vmid}/template"
        return self.post(endpoint)

    def configure_vm(self, node: str, vmid: int, config_data: dict) -> dict:
        """Configures VM hardware and Cloud-Init parameters."""
        endpoint = f"nodes/{node}/qemu/{vmid}/config"
        return self.post(endpoint, data=config_data)

    def configure_lxc(self, node: str, vmid: int, config_data: dict) -> dict:
        """Configures LXC container parameters."""
        endpoint = f"nodes/{node}/lxc/{vmid}/config"
        return self.put(endpoint, data=config_data)

    def start_vm(self, node: str, vmid: int) -> dict:
        """Starts the VM."""
        endpoint = f"nodes/{node}/qemu/{vmid}/status/start"
        return self.post(endpoint)

    def stop_vm(self, node: str, vmid: int) -> dict:
        """Stops the VM."""
        endpoint = f"nodes/{node}/qemu/{vmid}/status/stop"
        return self.post(endpoint)

    def start_lxc(self, node: str, vmid: int) -> dict:
        """Starts the LXC container."""
        endpoint = f"nodes/{node}/lxc/{vmid}/status/start"
        return self.post(endpoint)

    def stop_lxc(self, node: str, vmid: int) -> dict:
        """Stops the LXC container."""
        endpoint = f"nodes/{node}/lxc/{vmid}/status/stop"
        return self.post(endpoint)

    def reset_vm(self, node: str, vmid: int) -> dict:
        """Resets the VM (hard hardware reset)."""
        endpoint = f"nodes/{node}/qemu/{vmid}/status/reset"
        return self.post(endpoint)

    def get_vm_status(self, node: str, vmid: int) -> dict:
        """Retrieves current VM status."""
        endpoint = f"nodes/{node}/qemu/{vmid}/status/current"
        return self.get(endpoint)

    def get_lxc_status(self, node: str, vmid: int) -> dict:
        """Retrieves current LXC container status."""
        endpoint = f"nodes/{node}/lxc/{vmid}/status/current"
        return self.get(endpoint)

    def destroy_vm(self, node: str, vmid: int) -> dict:
        """Destroys the VM (purging all associated resources)."""
        endpoint = f"nodes/{node}/qemu/{vmid}"
        return self.delete(endpoint, params={"purge": 1})

    def destroy_lxc(self, node: str, vmid: int) -> dict:
        """Destroys the LXC container (purging all associated resources)."""
        endpoint = f"nodes/{node}/lxc/{vmid}"
        return self.delete(
            endpoint, params={"purge": 1, "destroy-unreferenced-disks": 1}
        )

    def resize_vm_disk(self, node: str, vmid: int, disk: str, size: str) -> dict:
        """Resizes a VM disk (e.g. disk='scsi0', size='32G' or '+10G')."""
        endpoint = f"nodes/{node}/qemu/{vmid}/resize"
        url = f"{self.api_url}/{endpoint.lstrip('/')}"
        # codeql [py/request-without-cert-validation]
        response = requests.put(
            url,
            headers=self.headers,
            data={"disk": disk, "size": size},
            verify=self.verify_ssl,
            timeout=15,
        )
        response.raise_for_status()
        return response.json()

    def resize_lxc_disk(self, node: str, vmid: int, disk: str, size: str) -> dict:
        """Resizes an LXC disk (e.g. disk='rootfs', size='40G' or '+20G')."""
        endpoint = f"nodes/{node}/lxc/{vmid}/resize"
        url = f"{self.api_url}/{endpoint.lstrip('/')}"
        # codeql [py/request-without-cert-validation]
        response = requests.put(
            url,
            headers=self.headers,
            data={"disk": disk, "size": size},
            verify=self.verify_ssl,
            timeout=15,
        )
        response.raise_for_status()
        return response.json()

    def get_vm_ip(self, node: str, vmid: int) -> str | None:
        """
        Retrieves the first non-loopback IPv4 address of the VM
        from the QEMU Guest Agent.
        """
        endpoint = f"nodes/{node}/qemu/{vmid}/agent/network-get-interfaces"
        try:
            res = self.get(endpoint)
            data = res.get("data", {})
            interfaces = data.get("result", [])
            if not interfaces:
                return None

            for interface in interfaces:
                ips = interface.get("ip-addresses", [])
                if not ips:
                    continue
                for ip in ips:
                    ip_addr = ip.get("ip-address")
                    ip_type = ip.get("ip-address-type")
                    if ip_type == "ipv4" and ip_addr and not ip_addr.startswith("127."):
                        return ip_addr
        except Exception as e:
            logger.debug(f"Failed to query guest agent network interfaces: {e}")
        return None

    def get_vm_list(self, node: str) -> list:
        """
        Returns a list of all QEMU virtual machines on the given node.

        Each entry is a dict with at minimum:
        ``vmid`` (int), ``name`` (str), ``status`` (str: running/stopped).
        """
        try:
            res = self.get(f"nodes/{node}/qemu")
            return res.get("data", [])
        except Exception as e:
            logger.warning(f"Failed to list QEMU VMs on node '{node}': {e}")
            return []

    def get_lxc_list(self, node: str) -> list:
        """
        Returns a list of all LXC containers on the given node.

        Each entry is a dict with at minimum:
        ``vmid`` (int), ``name`` (str), ``status`` (str: running/stopped).
        """
        try:
            res = self.get(f"nodes/{node}/lxc")
            return res.get("data", [])
        except Exception as e:
            logger.warning(f"Failed to list LXC containers on node '{node}': {e}")
            return []
