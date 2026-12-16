import ipaddress

import pytest

from infra.bootstrap import cluster_network


def test_selected_kubernetes_networks_do_not_overlap_vpc_or_each_other():
    config = cluster_network("10.42.0.0/16")
    pod = ipaddress.ip_network(config["cluster-cidr"])
    service = ipaddress.ip_network(config["service-cidr"])
    assert not pod.overlaps(service)
    assert not pod.overlaps(ipaddress.ip_network("10.42.0.0/16"))
    assert ipaddress.ip_address(config["cluster-dns"]) in service


@pytest.mark.parametrize("cidr", ["10.244.0.0/16", "10.96.0.0/16"])
def test_conflicting_vpc_is_rejected_before_cluster_installation(cidr):
    with pytest.raises(ValueError, match="overlap"):
        cluster_network(cidr)
