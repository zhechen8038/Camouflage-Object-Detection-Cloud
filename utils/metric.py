import numpy as np
from scipy import ndimage
from scipy.ndimage import convolve, distance_transform_edt as bwdist


class cal_fm:
    def __init__(self):
        pass

    def cal(self, pred, gt):
        binary = np.zeros_like(pred)
        binary[pred >= 0.5] = 1
        hard_gt = np.zeros_like(gt)
        hard_gt[gt > 0.5] = 1

        tp = (binary * hard_gt).sum()
        fp = (binary * (1 - hard_gt)).sum()
        fn = ((1 - binary) * hard_gt).sum()

        precision = tp / (tp + fp + 1e-8)
        recall = tp / (tp + fn + 1e-8)

        mean_f = (2 * precision * recall) / (precision + recall + 1e-8)
        return precision, recall, mean_f


class cal_mae:
    def cal(self, pred, gt):
        return np.mean(np.abs(pred - gt))


class cal_spe:
    def cal(self, pred, gt):
        binary = np.zeros_like(pred)
        binary[pred >= 0.5] = 1
        hard_gt = np.zeros_like(gt)
        hard_gt[gt > 0.5] = 1

        tn = ((1 - binary) * (1 - hard_gt)).sum()
        fp = (binary * (1 - hard_gt)).sum()
        specificity = tn / (tn + fp + 1e-8)
        return specificity


class cal_sen:
    def cal(self, pred, gt):
        binary = np.zeros_like(pred)
        binary[pred >= 0.5] = 1
        hard_gt = np.zeros_like(gt)
        hard_gt[gt > 0.5] = 1

        tp = (binary * hard_gt).sum()
        fn = ((1 - binary) * hard_gt).sum()
        sensitivity = tp / (tp + fn + 1e-8)
        return sensitivity

class cal_mdice:
    def __init__(self):
        pass

    def cal(self, pred, gt, eps=1e-6):
        """
        计算 mDice (mean Dice coefficient)
        :param pred: 预测的二值分割结果, 归一化到 [0,1]
        :param gt: 真实的二值分割标签, 归一化到 [0,1]
        :param eps: 防止除零的小值
        :return: Dice 系数
        """
        pred = (pred > 0.5).astype(np.float32)  # 二值化
        gt = (gt > 0.5).astype(np.float32)  # 二值化

        intersection = np.sum(pred * gt)  # 交集的像素数
        union = np.sum(pred) + np.sum(gt)  # 并集的像素数

        dice = (2.0 * intersection + eps) / (union + eps)  # 计算 Dice 系数
        return dice



class cal_sm(object):
    def __init__(self, alpha=0.5):
        self.alpha = alpha

    def cal(self, pred, gt):
        gt = gt > 0.5
        y = np.mean(gt)
        if y == 0:
            score = 1 - np.mean(pred)
        elif y == 1:
            score = np.mean(pred)
        else:
            score = self.alpha * self.object(pred, gt) + (1 - self.alpha) * self.region(pred, gt)
        return score

    def object(self, pred, gt):
        fg = pred * gt
        bg = (1 - pred) * (1 - gt)
        u = np.mean(gt)
        return u * self.s_object(fg, gt) + (1 - u) * self.s_object(bg, np.logical_not(gt))

    def s_object(self, in1, in2):
        x = np.mean(in1[in2])
        sigma_x = np.std(in1[in2])
        return 2 * x / (pow(x, 2) + 1 + sigma_x + 1e-8)

    def region(self, pred, gt):
        [y, x] = ndimage.center_of_mass(gt)
        y = int(round(y)) + 1
        x = int(round(x)) + 1
        [gt1, gt2, gt3, gt4, w1, w2, w3, w4] = self.divideGT(gt, x, y)
        pred1, pred2, pred3, pred4 = self.dividePred(pred, x, y)
        score1 = self.ssim(pred1, gt1)
        score2 = self.ssim(pred2, gt2)
        score3 = self.ssim(pred3, gt3)
        score4 = self.ssim(pred4, gt4)
        return w1 * score1 + w2 * score2 + w3 * score3 + w4 * score4

    def divideGT(self, gt, x, y):
        h, w = gt.shape
        area = h * w
        LT = gt[0:y, 0:x]
        RT = gt[0:y, x:w]
        LB = gt[y:h, 0:x]
        RB = gt[y:h, x:w]
        w1 = x * y / area
        w2 = y * (w - x) / area
        w3 = (h - y) * x / area
        w4 = (h - y) * (w - x) / area
        return LT, RT, LB, RB, w1, w2, w3, w4

    def dividePred(self, pred, x, y):
        h, w = pred.shape
        LT = pred[0:y, 0:x]
        RT = pred[0:y, x:w]
        LB = pred[y:h, 0:x]
        RB = pred[y:h, x:w]
        return LT, RT, LB, RB

    def ssim(self, in1, in2):
        in2 = np.float32(in2)
        h, w = in1.shape
        N = h * w
        x = np.mean(in1)
        y = np.mean(in2)
        sigma_x = np.var(in1)
        sigma_y = np.var(in2)
        sigma_xy = np.sum((in1 - x) * (in2 - y)) / (N - 1)
        alpha = 4 * x * y * sigma_xy
        beta = (x * x + y * y) * (sigma_x + sigma_y)
        if alpha != 0:
            score = alpha / (beta + 1e-8)
        elif alpha == 0 and beta == 0:
            score = 1
        else:
            score = 0
        return score

class cal_em(object):
    def cal(self, pred, gt):
        th = 2 * pred.mean()
        if th > 1:
            th = 1
        FM = np.zeros(gt.shape)
        FM[pred >= th] = 1
        FM = np.array(FM, dtype=bool)
        GT = np.array(gt, dtype=bool)
        dFM = np.double(FM)
        if (sum(sum(np.double(GT))) == 0):
            enhanced_matrix = 1.0 - dFM
        elif (sum(sum(np.double(~GT))) == 0):
            enhanced_matrix = dFM
        else:
            dGT = np.double(GT)
            align_matrix = self.AlignmentTerm(dFM, dGT)
            enhanced_matrix = self.EnhancedAlignmentTerm(align_matrix)
        [w, h] = np.shape(GT)
        score = sum(sum(enhanced_matrix)) / (w * h - 1 + 1e-8)
        return score

    def AlignmentTerm(self, dFM, dGT):
        mu_FM = np.mean(dFM)
        mu_GT = np.mean(dGT)
        align_FM = dFM - mu_FM
        align_GT = dGT - mu_GT
        align_Matrix = 2. * (align_GT * align_FM) / (align_GT * align_GT + align_FM * align_FM + 1e-8)
        return align_Matrix

    def EnhancedAlignmentTerm(self, align_Matrix):
        enhanced = np.power(align_Matrix + 1, 2) / 4
        return enhanced

